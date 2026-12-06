"""Scheduled relationship contacts, with private text used only when a route asks for it."""

from datetime import datetime, timedelta
import re

from companion_v2.conversation.reset import boundary
from companion_v2.execution.models import TaskError, digest, require, stamp
from companion_v2.foundation.refs import ScopeKind

from .contact_models import ContactIntent
from .models import EvidenceSnapshot, Opportunity, Thought, ThoughtKind
from .rhythm import sample


RELATIONSHIP_PURPOSES = ("affection", "care", "play", "repair", "invitation")
INVITATION_SLOT_CHANCE = 0.4
INVITATION_SPACING = timedelta(hours=4)

# One slot is one conversational opening. Give the model a purpose-specific
# direction instead of the same generic paragraph for every purpose, so a skip
# means "this specific opening is not natural", not "the template did not fit".
SLOT_PURPOSE_BRIEFS = {
    "affection": "关系窗口：可以表达一点具体的想念、亲近或撒娇；不把对方的沉默、旧情绪或未发生的事写成事实。",
    "care": "关系窗口：从角色自己注意到的小事或对方已知近况表达关心；不推断对方没吃饭、没睡好、生病或正在忙。",
    "play": "关系窗口：仅当近期对话、记忆或生活里有具体可接的梗或趣事时，轻松打趣一句；不要编造自言自语的冷笑话或无聊小游戏，找不到真实切口就跳过。",
    "repair": "关系窗口：只有近期对话确有具体摩擦、误解或对方明确表达不适时才温和承接并修复；没有具体摩擦直接跳过。",
    "invitation": "关系窗口：先从此刻的角色日程、近况或真实对话里找一个顺口邀约的由头；有理由才提一个具体活动，找不到就留白。",
}
SLOT_FALLBACK_BRIEF = ("关系窗口：由角色带来一个具体的小念头、观察或轻问题；不要求重大事件，"
                       "不把沉默、旧情绪或推测写成事实，没有合适内容就跳过。")

# Grounded slot-anchor cues: prevent unanchored random ``play`` / ``repair`` roulette
# when recent private text carries no playful or friction signal.
_SLOT_ANCHOR_CUES = {
    "play": re.compile(
        r"开个玩笑|讲个笑话|玩游戏|一起玩|好玩的|搞笑|笑死|哈哈|整活|玩梗|joke|play a game|let's play",
        re.IGNORECASE,
    ),
    "repair": re.compile(
        r"你刚才|你之前|刚刚那句|你说错|让我不舒服|别这样|不开心|生气|误会|委屈|sorry|stop doing|that hurt",
        re.IGNORECASE,
    ),
}


class RelationshipContactEvents:
    """Offer enabled relationship purposes in a normal contact window."""

    def __init__(self, contacts, messages):
        self.contacts, self.messages = contacts, messages
        self.runtime = contacts.runtime

    def _text(self, context, event, at):
        if context.scope.kind is not ScopeKind.PRIVATE:
            return ""
        if any(getattr(event, name, ()) for name in ("images", "audios", "videos", "forwards", "quotes")):
            return ""
        source = self.messages._read_source(event.source, context, event.capability, at)
        if source.content_hash != event.input_hash or digest(source.payload) != source.content_hash:
            raise TaskError("contact_input_changed", "relationship candidate requires its original private text")
        return source.payload[:8192]

    def select(self, context, preferences, event, at, *, purpose=None, prompt_judgement=False):
        text = self._text(context, event, at)
        if not text or purpose not in RELATIONSHIP_PURPOSES or preferences.reason(purpose):
            return None
        opportunity = Opportunity("relationship-diagnostic-" + digest([context.key, event.scoped_key, purpose, stamp(at)]),
            context.scope, at, at + timedelta(minutes=4))
        return self._candidate(context, preferences, event, (purpose,), at, mode="source",
                               opportunity=opportunity, source=event.source)

    def _latest_invitation(self, context, since, at):
        reset = boundary(self.runtime, context.scope)
        row = self.runtime.read_one("""SELECT MAX(d.delivered_at) AS delivered_at
            FROM proactive_contacts c JOIN background_deliveries d
              ON json_extract(d.request_json, '$.source_ref') = c.contact_id AND d.origin_key = c.origin_key
            WHERE c.origin_key = ? AND json_extract(c.record_json, '$.purpose') = 'invitation'
              AND d.owner = 'proactive.contact' AND d.state = 'delivered'
              AND d.delivered_at >= ? AND d.delivered_at <= ? AND d.rowid > ?""",
            (context.key, since, stamp(at), reset["background_sequence"] if reset else 0))
        return row["delivered_at"] if row is not None else None

    def prompt_candidates(self, context, preferences, event, at, *, opportunity=None,
                          last_input_at=None, chat_available=False, unanswered=0):
        """Use the slot as the cause; one slot rotates through one grounded enabled purpose.

        Retires unanchored random ``play`` cold-joke roulette and zero-friction
        ``repair`` roulette:
        - Whenever ``unanswered >= 1``, random ``play`` is hard-blocked.
        - In multi-purpose slots, ``repair`` only enters on verified friction cues
          and ``play`` only enters when recent private text carries an explicit
          playful cue (explicit single-purpose configs still work for targeted tests).
        """
        if opportunity is None:
            return None
        purposes = [purpose for purpose in RELATIONSHIP_PURPOSES if not preferences.reason(purpose)]
        if unanswered >= 1 and "play" in purposes:
            purposes.remove("play")
        recent_text = ""
        if "repair" in purposes or "play" in purposes:
            try:
                recent_text = self._text(context, event, at)
            except TaskError:
                recent_text = ""
        has_friction = bool(recent_text and _SLOT_ANCHOR_CUES["repair"].search(recent_text))
        has_play_cue = bool(recent_text and _SLOT_ANCHOR_CUES["play"].search(recent_text))
        sole_purpose = len(purposes) == 1 and not chat_available
        if "repair" in purposes and not has_friction and not (sole_purpose and unanswered == 0):
            purposes.remove("repair")
        if "play" in purposes and not has_play_cue and not (sole_purpose and unanswered == 0):
            purposes.remove("play")
        if "invitation" in purposes:
            last_input = last_input_at or stamp(event.received_at)
            recent_cutoff = stamp(at - INVITATION_SPACING)
            previous = self._latest_invitation(context, min(last_input, recent_cutoff), at)
            if previous and previous > last_input:
                purposes.remove("invitation")
            elif chat_available or len(purposes) > 1:
                chance = min(1.0, INVITATION_SLOT_CHANCE * preferences.weight("invitation"))
                if previous:
                    elapsed = opportunity.opened_at - datetime.fromisoformat(previous)
                    chance *= min(1.0, max(0.25, elapsed / INVITATION_SPACING))
                if sample([context.key, opportunity.opportunity_id, "invitation-slot"]) >= chance:
                    purposes.remove("invitation")
        if not purposes:
            return None
        seed = digest([context.key, opportunity.opportunity_id, "relationship-slot-purpose"])
        chosen = purposes[int(seed[:8], 16) % len(purposes)]
        return self._candidate(context, preferences, event, (chosen,), at, mode="slot", opportunity=opportunity)

    def _candidate(self, context, preferences, event, purposes, at, *, mode, opportunity, source=None):
        if not purposes:
            return None
        if opportunity is None or not opportunity.opened_at <= at < opportunity.expires_at:
            return None
        task_id = self.contacts.task_id(context, opportunity)
        if self.runtime.read_one("SELECT 1 FROM execution_tasks WHERE task_id = ?", (task_id,)) or self.runtime.read_one(
                "SELECT 1 FROM proactive_contacts WHERE task_id = ?", (task_id,)):
            return None
        marker = {"mode": mode, "purposes": list(purposes), "event_key": event.scoped_key,
                  "event_hash": event.input_hash, "expires_at": stamp(opportunity.expires_at)}
        summary = (SLOT_PURPOSE_BRIEFS.get(purposes[0], SLOT_FALLBACK_BRIEF)
                   if mode == "slot" else
                   "这是已确认私聊窗口中的关系主动联系机会；真实私聊只作背景，由角色自己发起自然表达，不当成刚收到的新输入，也不把用途标签当成事实。")
        sources = (source,) if source is not None else ()
        intents = tuple(ContactIntent(purpose, Thought(
            "relationship-thought-" + digest([marker, purpose]), opportunity, ThoughtKind.CONVERSATION,
            summary, EvidenceSnapshot(context.scope, at, sources), 1.0)) for purpose in purposes)
        return opportunity, intents, marker

    def validate(self, context, event, marker, at):
        if type(marker) is not dict:
            raise TaskError("contact_relationship_invalid", "relationship candidate marker is invalid")

        if set(marker) == {"mode", "purposes", "event_key", "event_hash", "expires_at"}:
            mode, purposes = marker["mode"], marker["purposes"]
            if (mode not in ("prompt", "slot", "source") or type(purposes) is not list
                    or not purposes or any(type(purpose) is not str for purpose in purposes)
                    or len(set(purposes)) != len(purposes)):
                raise TaskError("contact_relationship_invalid", "relationship candidate marker is invalid")
        else:
            raise TaskError("contact_relationship_invalid", "relationship candidate marker is invalid")
        if (any(type(purpose) is not str or purpose not in RELATIONSHIP_PURPOSES for purpose in purposes)
                or marker["event_key"] != event.scoped_key or not marker["expires_at"]):
            raise TaskError("contact_relationship_changed", "relationship candidate no longer matches its turn")
        if marker["event_hash"] != event.input_hash or event.received_at > at:
            raise TaskError("contact_relationship_changed", "relationship opportunity lost its original private turn")
        if mode == "prompt":
            text = self._text(context, event, at)
            if digest(text) != marker["event_hash"]:
                raise TaskError("contact_relationship_changed", "legacy relationship evidence changed")
            preferences = require(self.contacts.preferences.read(context, observed_at=at))
            expires = event.received_at + timedelta(
                seconds=preferences.values["event_max_age_seconds"])
            if marker["expires_at"] != stamp(expires) or at >= expires:
                raise TaskError("contact_relationship_expired", "legacy relationship evidence is no longer current")
        else:
            try:
                expires = datetime.fromisoformat(marker["expires_at"])
            except (TypeError, ValueError):
                raise TaskError("contact_relationship_invalid", "relationship opportunity expiry is invalid")
            if stamp(expires) != marker["expires_at"] or at >= expires:
                raise TaskError("contact_relationship_expired", "relationship opportunity is no longer current")
            preferences = require(self.contacts.preferences.read(context, observed_at=at))
        if not any(preferences.reason(purpose) is None for purpose in purposes):
            raise TaskError("contact_relationship_expired", "no relationship purpose remains enabled")
