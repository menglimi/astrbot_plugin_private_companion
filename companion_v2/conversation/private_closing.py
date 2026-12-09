"""Deterministic private-chat closing guard over validated native dialogue.

AstrBot's core private reply path has no silent action: every admitted input that
reaches the default pipeline produces a model request and, normally, a message.
That is the right default for a companion, but it turns a polite closing into a
loop when both sides keep saying goodnight.  This module owns the one narrow
exception: when the current private message is *only* a closing expression and
the role has already closed the conversation, the host may skip the model.

The guard is deliberately conservative:

* it never runs without validated dialogue history, and it fails open;
* the current message must consist only of closing vocabulary (goodnight,
  farewell, thanks, acknowledgement, morning greeting or affection), so a
  question, request, feeling, media attachment or new content is never silenced;
* the role must have already sent a strong closing (goodnight, farewell, thanks,
  morning greeting or affection) inside the configured window, or the user must
  have already closed twice in a row;
* it does not call a model, send, sleep or write storage itself.

Everything here is a pure function over caller-provided text and already
authorized dialogue.  Identity, history validation, configuration reads and the
actual pre-model skip stay in the host and ``InboundNoReplyLedger``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import re
import unicodedata

from companion_v2.configuration.models import ConfigurationError
from companion_v2.conversation.text_processing import (
    has_closing_tag, strip_closing_protocol, strip_trailing_meta_protocol,
)
from companion_v2.conversation.trailing_meta import extract_trailing_meta
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle


CLOSING_TAG_INSTRUCTION = (
    "【自然收尾标记】当你本轮回复明确是在和对方道别、互道晚安或自然结束这一段对话、"
    "并且不再追问也不期待对方继续接话时，可在回复末尾附带不可见标签 <pc_closing/>（发送前会自动剥离）；"
    "只要回复包含提问、请求或新话题，就不要附带该标签。"
)


DEFAULTS = {
    "private_closing_guard_enabled": True,
    "private_closing_guard_window_seconds": 1800,
    "private_closing_guard_prompt_enabled": True,
}
LIMITS = {
    "private_closing_guard_window_seconds": (60, 7200),
}
# A pure closing is short by nature; the bound also keeps tokenization cheap and
# prevents a long paragraph that happens to end with "晚安" from being treated
# as a closing.
MAX_CLOSING_CHARS = 48
# The role's own message may be longer and may contain a short closing tail, for
# example "今天辛苦了，好好休息，晚安".  Still bounded so a whole essay cannot
# become a closing just because its last word is "晚安".
MAX_BOT_CLOSING_CHARS = 120

# Pure A-class protocol & punctuation helpers (zero semantic keyword lexicons).
_MEDIA_PLACEHOLDER = re.compile(
    r"(?:\[(?:图片|语音|音频|视频|文件|合并转发|引用消息|分享卡片)[^\]]*\])"
    r"|(?:【(?:图片|语音|音频|视频|文件|合并转发|引用消息|分享卡片)[^】]*】)")
_QUESTION_PUNCTUATION = re.compile(r"[?？]")
_ISO_TIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})")


@dataclass(frozen=True)
class Settings:
    """The three operator-visible switches, validated at the read boundary."""

    enabled: bool = True
    window_seconds: int = 1800
    prompt_enabled: bool = True

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ConfigurationError("reply_configuration_invalid",
                                     "private closing guard enabled must be boolean")
        if type(self.prompt_enabled) is not bool:
            raise ConfigurationError("reply_configuration_invalid",
                                     "private closing prompt switch must be boolean")
        minimum, maximum = LIMITS["private_closing_guard_window_seconds"]
        if type(self.window_seconds) is not int or not minimum <= self.window_seconds <= maximum:
            raise ConfigurationError("reply_configuration_invalid",
                                     "private closing window is out of range")

    @classmethod
    def from_values(cls, values=None):
        values = values or {}
        return cls(
            enabled=values.get("private_closing_guard_enabled", DEFAULTS["private_closing_guard_enabled"]),
            window_seconds=values.get("private_closing_guard_window_seconds",
                                      DEFAULTS["private_closing_guard_window_seconds"]),
            prompt_enabled=values.get("private_closing_guard_prompt_enabled",
                                      DEFAULTS["private_closing_guard_prompt_enabled"]),
        )


def validate(values):
    """Read-side contract used by the reply settings owner."""
    Settings.from_values(values)
    return values


def normalize(text):
    """Drop media labels, punctuation, symbols, whitespace and case.

    Emoji are symbols, so an emoji-only message normalizes to "".  Digits are
    kept, which means a message such as "23:00 晚安" does not become a pure
    closing; a time can be substantive even when followed by goodnight.
    """
    compact = _MEDIA_PLACEHOLDER.sub("", str(text or ""))
    kept = []
    for char in compact:
        if char.isspace() or unicodedata.category(char)[0] in "PSCZ":
            continue
        kept.append(char)
    return "".join(kept).casefold()


def closing_categories(text, *, prototype_router=None, query_vector=None):
    """Return closing categories via ``SemanticPrototypeRouter`` (Fail-Open to ``()``).

    Never scans hand-written Chinese farewell/goodnight token tables. Question
    punctuation (``?`` / ``？``) is always treated as non-closing.
    """
    raw = str(text or "")
    if _QUESTION_PUNCTUATION.search(raw):
        return ()
    compact = normalize(raw)
    if not compact or len(compact) > MAX_CLOSING_CHARS:
        return ()
    if prototype_router is not None and query_vector is not None:
        route_fn = getattr(prototype_router, "route_vector", None)
        if callable(route_fn):
            match = route_fn(query_vector)
            if getattr(match, "matched", False):
                if match.route == "closing":
                    return ("prototype_closing",)
                if match.route == "playful_goodnight":
                    return ("playful_goodnight",)
    return ()


def is_closing(text, *, prototype_router=None, query_vector=None):
    return bool(closing_categories(text, prototype_router=prototype_router, query_vector=query_vector))


def question_or_request(text):
    """Pure syntactic question-mark check (no hand-written Chinese request lexicon)."""
    return bool(_QUESTION_PUNCTUATION.search(str(text or "")))


def role_closed(text, *, explicit_closing=False, prototype_router=None, query_vector=None):
    """Whether the role's own message closed the conversation via protocol tags or prototype."""
    raw = str(text or "")
    _, meta = extract_trailing_meta(raw)
    if not explicit_closing and meta.closing is False:
        return False
    tagged = bool(explicit_closing) or meta.closing is True or has_closing_tag(raw)
    visible = strip_closing_protocol(strip_trailing_meta_protocol(raw))
    if not visible.strip():
        return False
    if question_or_request(visible):
        return False
    compact = normalize(visible)
    if not compact or len(compact) > MAX_BOT_CLOSING_CHARS:
        return False
    if tagged:
        return True
    if prototype_router is not None and query_vector is not None:
        route_fn = getattr(prototype_router, "route_vector", None)
        if callable(route_fn):
            match = route_fn(query_vector)
            if getattr(match, "matched", False) and match.route == "closing":
                return True
    return False


def _moment(value):
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str) and _ISO_TIME.fullmatch(value.strip()):
        try:
            moment = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc)


def _last_exchange(dialogue):
    """Return ``(last assistant, last user before it)`` from chronological items."""
    items = tuple(item for item in (dialogue or ()) if isinstance(item, dict))
    assistant_index = None
    for index in range(len(items) - 1, -1, -1):
        if items[index].get("speaker") == "assistant":
            assistant_index = index
            break
    if assistant_index is None:
        return None, None
    prior_user = None
    for index in range(assistant_index - 1, -1, -1):
        if items[index].get("speaker") == "user":
            prior_user = items[index]
            break
    return items[assistant_index], prior_user


def closing_decision(
    settings,
    dialogue,
    *,
    current_text,
    at,
    has_media=False,
    turn_intent_bundle=None,
    prototype_router=None,
    query_vector=None,
):
    """Decide whether this private turn is the redundant half of a closing loop.

    Resolves closing intent strictly via authoritative ``TurnIntentBundle``
    (Laya or offline ``prototype_router``), explicit ``<pc_closing/>`` /
    ``<pc_meta>`` protocol tags, or direct ``SemanticPrototypeRouter`` fallback,
    failing open to ``not_a_closing`` whenever signals are absent.
    """
    base = {
        "suppress_reply": False, "action": "reply", "reason": "not_evaluated",
        "last_reply_at": None, "categories": (), "last_assistant_closing": False,
        "prior_user_closing": False, "window_seconds": settings.window_seconds,
    }
    if not settings.enabled:
        return {**base, "reason": "disabled"}
    categories = closing_categories(
        current_text,
        prototype_router=prototype_router,
        query_vector=query_vector,
    )
    assistant, prior_user = _last_exchange(dialogue)
    evidence = dict(base)
    role_closed_flag, prior_closed, delta = False, False, None
    if assistant is not None:
        role_at = _moment(assistant.get("at"))
        now = _moment(at)
        if role_at is not None and now is not None:
            delta = (now - role_at).total_seconds()
            if 0 <= delta <= settings.window_seconds:
                role_closed_flag = role_closed(
                    assistant.get("text"),
                    explicit_closing=bool(assistant.get("closing_tag")),
                )
                prior_closed = bool(
                    prior_user is not None
                    and (
                        bool(prior_user.get("closing_tag"))
                        or is_closing(prior_user.get("text"))
                    )
                )
                evidence.update(
                    last_reply_at=assistant.get("at"),
                    last_assistant_closing=role_closed_flag,
                    prior_user_closing=prior_closed,
                )
    if categories:
        evidence["categories"] = categories
    if has_media:
        return {**evidence, "reason": "media_input"}
    bundle = coerce_turn_intent_bundle(turn_intent_bundle)
    if bundle is not None and bundle.is_authoritative and bundle.has_head("private_closing_intent"):
        prefix = "laya_bundle" if bundle.is_laya_bundle else "prototype_bundle"
        intent = bundle.private_closing_intent
        if intent == "continue":
            return {**evidence, "suppress_reply": False, "action": "reply",
                    "reason": f"{prefix}_continue", "categories": ()}
        if intent == "playful_goodnight":
            return {**evidence, "suppress_reply": False, "action": "reply",
                    "reason": f"{prefix}_playful_goodnight",
                    "categories": evidence["categories"] or ("playful_goodnight",)}
        bundle_categories = evidence["categories"] or (f"{prefix}_closing",)
        evidence["categories"] = bundle_categories
        if assistant is None:
            return {**evidence, "reason": "no_role_reply"}
        if delta is None:
            return {**evidence, "reason": "history_time_unknown"}
        if delta < 0:
            return {**evidence, "reason": "history_after_input",
                    "last_reply_at": assistant.get("at")}
        if delta > settings.window_seconds:
            return {**evidence, "reason": "outside_window",
                    "last_reply_at": assistant.get("at")}
        if role_closed_flag:
            return {**evidence, "suppress_reply": True, "action": "silent",
                    "reason": f"{prefix}_role_already_closed"}
        if prior_closed:
            return {**evidence, "suppress_reply": True, "action": "silent",
                    "reason": f"{prefix}_repeated_user_closing"}
        if bundle.is_laya_bundle and not question_or_request(assistant.get("text")):
            return {**evidence, "suppress_reply": True, "action": "silent",
                    "reason": f"{prefix}_role_already_closed"}
        return {**evidence, "reason": "role_did_not_close"}
    if not categories or categories == ("playful_goodnight",):
        return {**evidence, "reason": "not_a_closing"}
    if assistant is None:
        return {**base, "reason": "no_role_reply"}
    if delta is None:
        return {**base, "reason": "history_time_unknown"}
    if delta < 0:
        return {**base, "reason": "history_after_input",
                "last_reply_at": assistant.get("at")}
    if delta > settings.window_seconds:
        return {**base, "reason": "outside_window",
                "last_reply_at": assistant.get("at")}
    if role_closed_flag:
        return {**evidence, "suppress_reply": True, "action": "silent",
                "reason": "role_already_closed"}
    if prior_closed:
        return {**evidence, "suppress_reply": True, "action": "silent",
                "reason": "repeated_user_closing"}
    return {**evidence, "reason": "role_did_not_close"}


def closing_instruction(settings, decision):
    """A short per-turn note for the cases that cannot be skipped outright."""
    if not settings.enabled or not settings.prompt_enabled:
        return ""
    if not isinstance(decision, dict) or decision.get("suppress_reply"):
        return ""
    if decision.get("last_assistant_closing"):
        return (
            "【对话收尾】上一轮你已经用晚安、道别或感谢一类话收尾。对方这句如果仍然只是"
            "收尾、致谢或简短应声，就不要再补一条同义道别，也不要另起话题、追问或索要回应；"
            "让对话自然停在这里。出现新的问题、请求或需要接住的明确情绪时再正常回应。"
        )
    if decision.get("prior_user_closing"):
        return (
            "【对话收尾】对方上一句已经在道别或收尾。若本轮仍然只是收尾，不必为了礼貌再追一句；"
            "有新问题、请求或需要回应的事实再正常回应。"
        )
    return ""
