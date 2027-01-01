"""Short-lived group pauses and corrections to whom a message addresses."""

from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass, field
from time import monotonic
from weakref import WeakValueDictionary

from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.group_mentions import group_message_parts
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError

from .group_admission import group_trigger_facts


EXTRA = "_companion_group_courtesy"
QUIET = "group_quiet"
REDIRECTED = "group_addressed_elsewhere"
DENIALS = frozenset({QUIET, REDIRECTED})
_PAUSE_SECONDS = 600
_FOLLOWUP_SECONDS = 90
_REDIRECT_SECONDS = 10

# Compact structural framing strippers + canonical command stems replace the
# sprawling nested regex wordlist while preserving exact pause/resume coverage.
_POLITE_PREFIXES = ("麻烦", "请", "你", "先", "暂时")
_TRAILING_PARTICLES = ("吧", "哈", "啦", "了")
_DURATION_TAILS = ("一会儿", "一会", "会儿", "一阵子", "片刻", "一下", "会", "点")
_PAUSE_EXACT_STEMS = frozenset({
    "退下", "消停", "安静", "别出声", "别吭声", "别说话", "别接话", "别插话", "别回",
    "别再吭声", "别再说话", "别再接话", "别再插话", "别再回",
    "不要说话", "不要接话", "不要插话", "不要再说话", "不要再接话", "不要再插话",
})
_RESUME_EXACT_STEMS = frozenset({
    "回来", "出来", "恢复聊天",
    "可以回来", "可以出来", "可以接话", "可以说话",
})


def _strip_courtesy_wrappers(text: str) -> str:
    body = str(text or "").strip().rstrip("。！!～~. ")
    changed = True
    while changed and body:
        changed = False
        for prefix in _POLITE_PREFIXES:
            if body.startswith(prefix) and len(body) > len(prefix):
                body = body[len(prefix):].lstrip(" ，、,:：")
                changed = True
                break
    for tail in _TRAILING_PARTICLES:
        if body.endswith(tail) and len(body) > len(tail):
            body = body[:-len(tail)]
            break
    for tail in _DURATION_TAILS:
        if body.endswith(tail) and len(body) > len(tail):
            body = body[:-len(tail)]
            break
    return body


def parse_courtesy_directive(text: str | None) -> str:
    """Return ``'pause'``, ``'resume'``, or ``''`` for a short direct group courtesy directive."""
    if not isinstance(text, str):
        return ""
    stripped = text.strip().rstrip("。！!～~. ")
    if not stripped or len(stripped) > 32:
        return ""
    stem = _strip_courtesy_wrappers(stripped)
    if stem in _PAUSE_EXACT_STEMS:
        return "pause"
    if stem in _RESUME_EXACT_STEMS:
        return "resume"
    return ""


def _might_contain_courtesy_directive(text: str | None) -> bool:
    if not isinstance(text, str):
        return False
    cleaned = text.strip().rstrip("。！!～~. ")
    if not cleaned or len(cleaned) > 160:
        return False
    if parse_courtesy_directive(cleaned):
        return True
    # Allow a bot-name / wakeup prefix separated by punctuation or whitespace.
    for sep in ("，", ",", "、", "：", ":", " "):
        if sep in cleaned:
            tail = cleaned.rsplit(sep, 1)[-1].strip()
            if parse_courtesy_directive(tail):
                return True
    return any(
        cleaned.endswith(stem) or (stem in cleaned[-12:])
        for stem in ("安静", "消停", "退下", "别出声", "别吭声", "别说话", "别接话", "别插话",
                     "别回", "回来", "出来", "恢复聊天", "可以接话", "可以说话")
    )


def _message_text(event, account_id):
    text = []
    for part in group_message_parts(event, account_id):
        if isinstance(part, Mapping):
            kind = part.get("type")
            data = part.get("data")
            value = data.get("text") if isinstance(data, Mapping) else None
        else:
            raw_kind = getattr(part, "type", None)
            kind = getattr(raw_kind, "value", raw_kind)
            value = getattr(part, "text", None)
        if kind in ("Plain", "text") and isinstance(value, str):
            text.append(value)
        elif kind not in ("At", "at", "Reply", "reply"):
            return None
    return "".join(text).strip().rstrip("。！!～~. ")


@dataclass
class _Room:
    epoch: int = 0
    until: float = 0
    paused_by: str = ""
    sent_to: OrderedDict = field(default_factory=OrderedDict)
    pending: deque = field(default_factory=lambda: deque(maxlen=256))
    # Only live, independently retained events can still need their turn.
    by_id: WeakValueDictionary = field(default_factory=WeakValueDictionary)


@dataclass
class _Turn:
    room: _Room
    epoch: int
    sender: str
    at: float
    text: str | None
    facts: dict
    reason: str = ""
    sent: bool = False
    direct: bool = False
    command_handled: bool = False
    unsolicited: bool = False
    answered: bool = False

    def hold_reason(self):
        if self.epoch != self.room.epoch:
            return QUIET
        if self.answered and self.unsolicited and not self.sent and not self.direct:
            return REDIRECTED
        return self.reason


def hold_reason(event):
    getter = getattr(event, "get_extra", None)
    turn = getter(EXTRA) if callable(getter) else None
    reason = getattr(turn, "hold_reason", None)
    return reason() if callable(reason) else ""


def require_group_courtesy(event):
    reason = hold_reason(event)
    if reason:
        raise TaskError(reason, "group conversation superseded this reply")


class GroupCourtesy:
    def __init__(self, clock=monotonic):
        self.clock = clock
        self.rooms = {}

    def observe(self, event, target):
        turn = event.get_extra(EXTRA)
        if isinstance(turn, _Turn):
            return turn
        route = group_event_route(event)
        room = self.rooms.setdefault(target.route_key, _Room())
        at = self.clock()
        facts = group_trigger_facts(event, target.account_id)
        text = _message_text(event, target.account_id)
        if route.platform_name == "discord" and text and facts["mentions_others"]:
            # AstrBot leaves Discord user mentions in Plain instead of separate At parts.
            remainder = text
            for uid in facts["mentioned_other_ids"]:
                remainder = remainder.replace(f"<@{uid}>", "").replace(f"<@!{uid}>", "")
            if not remainder.strip():
                text = ""
        direct = facts["mentioned"] or facts["quoted_bot"] or (facts["native_wakeup"] and not facts["mentions_all"])
        turn = _Turn(room, room.epoch, route.sender_id, at, text, facts, direct=direct)
        event.set_extra(EXTRA, turn)
        # A peer replying to this exact event has taken the floor. Regular
        # chatter, same-sender corrections and direct requests keep their place.
        if not direct and (text or facts["has_image"]):
            for message_id in facts["reply_ids"]:
                earlier = room.by_id.get(message_id)
                if earlier is not None and earlier.sender != turn.sender and not earlier.sent:
                    earlier.answered = True
        if not direct and not facts["reply_ids"]:
            room.by_id[route.event_id] = turn
        while room.pending and at - room.pending[0].at > _REDIRECT_SECONDS:
            room.pending.popleft()
        if (facts["mentions_others"] and not facts["mentioned"] and not facts["mentions_all"]
                and text == "" and not facts["reply_ids"]):
            for earlier in room.pending:
                if earlier.sender == turn.sender and not earlier.sent and not earlier.direct:
                    earlier.reason = REDIRECTED
            turn.reason = REDIRECTED
        elif at < room.until:
            turn.reason = QUIET
        elif text and not direct and not (facts["mentions_others"] or facts["mentions_all"] or facts["reply_ids"]):
            room.pending.append(turn)
        self._apply_command(turn)
        return turn

    @staticmethod
    def needs_wakeup_settings(turn):
        text = turn.text
        return (not turn.command_handled and bool(text) and len(text) <= 160
                and _might_contain_courtesy_directive(text))

    def apply_wakeup_settings(self, turn, wakeup, *, quoted_bot=False):
        turn.direct = turn.direct or quoted_bot
        words = []
        if wakeup["group_wakeup_enabled"]:
            words.extend(wakeup["group_wakeup_direct_words"])
            if wakeup["group_wakeup_bot_name_enabled"]:
                words.append(wakeup["group_wakeup_bot_name"])
            if turn.sender in wakeup["group_wakeup_primary_member_ids"]:
                words.extend(wakeup["group_wakeup_owner_direct_words"])
        body = turn.text.lstrip("@")
        for word in sorted(filter(None, words), key=len, reverse=True):
            if body.casefold().startswith(word.casefold()):
                turn.direct = True
                turn.text = body[len(word):].lstrip(" ，、,:：")
                break
        self._apply_command(turn)

    def apply_turn_intent(self, event, turn_intent_bundle=None, *, directive: str = ""):
        """Apply an authoritative Laya ``TurnIntentBundle`` or explicit directive.

        When a structured Laya bundle reports ``turn_posture == "playful"``, a
        joking tease never triggers a 10-minute room mute; an explicit
        ``directive`` (``"pause"`` or ``"resume"``) bypasses text heuristics.
        """
        getter = getattr(event, "get_extra", None)
        turn = getter(EXTRA) if callable(getter) else None
        if not isinstance(turn, _Turn):
            return False
        bundle = coerce_turn_intent_bundle(turn_intent_bundle)
        if bundle is not None and bundle.is_laya_bundle and bundle.has_head("turn_posture"):
            if bundle.turn_posture == "playful" and not directive:
                if turn.command_handled and turn.room.paused_by == turn.sender and turn.room.until > turn.at:
                    turn.room.until = 0
                    turn.room.paused_by = ""
                    turn.reason = ""
                    turn.command_handled = False
                return True
        clean_dir = str(directive or "").strip().lower()
        if clean_dir in {"pause", "resume"}:
            return self._apply_directive(turn, clean_dir)
        return False

    def _apply_directive(self, turn, directive: str) -> bool:
        facts, room = turn.facts, turn.room
        if (turn.epoch != room.epoch
                or facts["mentions_others"] or facts["mentions_all"]
                or (facts["reply_ids"] and not turn.direct)):
            return False
        if directive == "resume" and turn.at < room.until and room.paused_by == turn.sender:
            room.until = 0
            room.paused_by = ""
            turn.reason = QUIET
            turn.command_handled = True
            return True
        if directive == "pause" and turn.at >= room.until and (
                turn.direct or turn.at - room.sent_to.get(turn.sender, float("-inf")) <= _FOLLOWUP_SECONDS
        ):
            room.epoch += 1
            room.until = turn.at + _PAUSE_SECONDS
            room.paused_by = turn.sender
            turn.epoch = room.epoch
            turn.reason = QUIET
            turn.command_handled = True
            return True
        return False

    def _apply_command(self, turn):
        if not turn.text or len(turn.text) > 160:
            return
        directive = parse_courtesy_directive(turn.text)
        if directive:
            self._apply_directive(turn, directive)

    def note_sent(self, event):
        getter = getattr(event, "get_extra", None)
        turn = getter(EXTRA) if callable(getter) else None
        if isinstance(turn, _Turn):
            turn.sent = True
            sent_to = turn.room.sent_to
            sent_to[turn.sender] = self.clock()
            sent_to.move_to_end(turn.sender)
            if len(sent_to) > 256:
                sent_to.popitem(last=False)
