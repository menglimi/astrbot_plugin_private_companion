"""Short-lived group pauses and corrections to whom a message addresses."""

from collections import OrderedDict, deque
from collections.abc import Mapping
from dataclasses import dataclass, field
import re
from time import monotonic
from weakref import WeakValueDictionary

from companion_v2.adapters.astrbot.group import group_event_route
from companion_v2.adapters.astrbot.group_mentions import group_message_parts
from companion_v2.execution.models import TaskError

from .group_admission import group_trigger_facts


EXTRA = "_companion_group_courtesy"
QUIET = "group_quiet"
REDIRECTED = "group_addressed_elsewhere"
DENIALS = frozenset({QUIET, REDIRECTED})
_PAUSE_SECONDS = 600
_FOLLOWUP_SECONDS = 90
_REDIRECT_SECONDS = 10
_PAUSE = re.compile(
    r"(?:麻烦|请)?(?:你)?(?:先|暂时)?"
    r"(?:退下|消停点?|安静|别(?:再)?(?:接话|插话|说话|吭声|回了)|不要(?:再)?(?:接话|插话|说话)|别出声)"
    r"(?:一会儿?|会儿?|一下|片刻|一阵子)?(?:吧|哈|啦|了)?$"
)
_RESUME = re.compile(r"(?:你)?(?:可以(?:回来|出来|接话|说话)了?|回来吧|出来吧|恢复聊天)$")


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
                and bool(_PAUSE.search(text) or _RESUME.search(text)))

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

    def _apply_command(self, turn):
        facts, room, text = turn.facts, turn.room, turn.text
        if (turn.epoch != room.epoch or not text or len(text) > 160
                or facts["mentions_others"] or facts["mentions_all"]
                or (facts["reply_ids"] and not turn.direct)):
            return
        if turn.at < room.until and room.paused_by == turn.sender and _RESUME.fullmatch(text):
            room.until = 0
            room.paused_by = ""
            turn.reason = QUIET
            turn.command_handled = True
        elif turn.at >= room.until and _PAUSE.fullmatch(text) and (
                turn.direct or turn.at - room.sent_to.get(turn.sender, float("-inf")) <= _FOLLOWUP_SECONDS
        ):
            room.epoch += 1
            room.until = turn.at + _PAUSE_SECONDS
            room.paused_by = turn.sender
            turn.epoch = room.epoch
            turn.reason = QUIET
            turn.command_handled = True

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
