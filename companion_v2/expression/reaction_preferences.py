"""Per-speaker reaction boundaries and feedback from confirmed deliveries."""

from collections.abc import Mapping
import json
import re
from datetime import datetime

from companion_v2.conversation.messages import source_from_document
from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError, digest
from companion_v2.expression.feedback import _PLAYFUL_BANTER


ASSET = r"(?:表情包|表情|反应图|贴纸|梗图|斗图)"
OPT_OUT = (
    rf"(?:别|不要|不用再|停止).{{0,8}}(?:发|用|贴).{{0,8}}{ASSET}",
    rf"(?:不想看|不需要|关闭|停用).{{0,6}}{ASSET}",
    rf"{ASSET}.{{0,6}}(?:以后)?(?:别|不要|不用再).{{0,4}}(?:发|用|贴)",
)
OPT_IN = (
    rf"(?:继续|恢复|重新开启|重新启用).{{0,6}}(?:自动)?(?:发|用)?{ASSET}",
    rf"(?:开启|启用|打开).{{0,6}}(?:自动)?{ASSET}",
)
_CLAUSE_SPLIT_RE = re.compile(r"[，,。！？!?;；\n]+")
_REQUEST_LEADIN = r"(?:顺便|另外|还有|对了|再|也|然后|并且|最后|而且)"
_REQUEST_PREFIX = (
    rf"(?:{_REQUEST_LEADIN}){{0,2}}"
    rf"(?:你)?(?:可以|能不能|能)?(?:{_REQUEST_LEADIN})?"
    rf"(?:请|帮我|帮忙|快|再)?"
)
_REQUEST_TARGET = r"给(?:这条消息|那条消息|这条|那条|我的回复|我的消息|我|它)?"
_REQUEST_VERB = r"(?:贴|发|来|配|补|整|甩|找)"
_REQUEST_GAP = r"(?:(?!别|不要|不用|停止).){0,12}"
_REQUEST_TAIL = (
    r"(?:(?:试试看?|看看|瞧瞧|玩玩)(?:吧|呀|啊|呗|嘛|哦|呢|吗|好不好|行不行|可以吗)?"
    r"|(?:吧|呀|啊|呗|嘛|哦|呢|吗|好不好|行不行|可以吗))?"
    r"[!！?？~～.。…]*"
)
REQUEST = (
    rf"^{_REQUEST_PREFIX}(?:{_REQUEST_TARGET})?"
    rf"{_REQUEST_VERB}(?![了过]){_REQUEST_GAP}{ASSET}{_REQUEST_TAIL}$",
    rf"^(?:{_REQUEST_LEADIN}){{0,2}}(?:(?:你)?(?:可以|能不能|能)?(?:{_REQUEST_LEADIN})?(?:请|帮我)?(?:想看|要看)"
    rf"|(?:你)?(?:可以|能不能|能)?(?:{_REQUEST_LEADIN})?(?:请)?(?:给我|帮我))"
    rf"{_REQUEST_GAP}{ASSET}{_REQUEST_TAIL}$",
    rf"^(?:{_REQUEST_LEADIN}){{0,2}}{ASSET}(?:{_REQUEST_VERB}(?![了过])(?:一?[张个枚])?|一?[张个枚]){_REQUEST_TAIL}$",
)
NEGATIVE = (
    rf"(?:刚才|上一张|那张|这张).{{0,10}}(?:{ASSET})?.{{0,8}}(?:不合适|不贴切|不喜欢|尴尬|难看)",
    rf"{ASSET}.{{0,8}}(?:不合适|不贴切|不喜欢|尴尬|难看)",
)
POSITIVE = (
    rf"(?:刚才|上一张|那张|这张).{{0,10}}(?:{ASSET})?.{{0,8}}(?:不错|合适|贴切|喜欢|好笑|好用)",
    rf"{ASSET}.{{0,8}}(?:不错|合适|贴切|喜欢|好笑|好用)",
    r"^(?:太贴了|太适合了|这张可以|好好笑|笑死了?|绝了)$",
)
REACTION_FEEDBACK_WINDOW_SECONDS = 15 * 60


def _compact(text):
    return re.sub(r"\s+", "", text or "").casefold()


def split_clauses(text):
    clauses = []
    for part in _CLAUSE_SPLIT_RE.split(text or ""):
        compact = _compact(part)
        if compact:
            clauses.append(compact)
    return clauses


def matches(patterns, text):
    compact = _compact(text)
    if patterns is REQUEST:
        if any(re.search(pattern, compact) for pattern in OPT_OUT):
            return False
        return any(
            re.search(pattern, clause)
            for clause in split_clauses(text)
            for pattern in patterns
        )
    return any(re.search(pattern, compact) for pattern in patterns)


class ReactionPreferences:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.messages = service.app.messages

    @staticmethod
    def actor(context):
        return digest(["reaction-speaker.v1", context.scope.key,
                       context.actor.principal.native_account_id])

    def prepare(self, context, batch_id):
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        rows = self.messages.runtime.read_all(
            "SELECT event_key,event_json FROM conversation_inputs WHERE batch_id=? AND withdrawn=0 ORDER BY position",
            (batch_id,))
        requested = False
        for row in rows:
            event = json.loads(row["event_json"])
            if event["principal"]["native_account_id"] != context.actor.principal.native_account_id:
                continue
            source = source_from_document(event["source"])
            record = self.messages._read_source(source, context, "text", self.service.app.now())
            if not isinstance(record.payload, str):
                continue
            text = record.payload[:2000]
            out = matches(OPT_OUT, text)
            if out:
                requested = False
            elif matches(REQUEST, text):
                requested = True
            self._observe(owner, actor, row["event_key"], text,
                          datetime.fromisoformat(event["received_at"]).timestamp())
        with self.store.db() as db:
            db.execute("INSERT OR REPLACE INTO reaction_turns VALUES (?,?,?,?)",
                       (batch_id, owner, actor, int(requested)))

    def prepare_native(self, context, turn_id, *, event_id, text, at,
                       authoritative_feedback=None, defer_feedback=False, turn_intent_bundle=None):
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        bundle = coerce_turn_intent_bundle(turn_intent_bundle)
        event_key = "native:" + digest([context.key, event_id])
        if bundle is not None and bundle.is_laya_bundle and (
                bundle.has_head("sticker_pref_signal") or bundle.has_head("media_request")):
            sticker_signal = bundle.sticker_pref_signal if bundle.has_head("sticker_pref_signal") else None
            media_request = bundle.media_request if bundle.has_head("media_request") else None
            out, enabled = sticker_signal == "opt_out", sticker_signal == "opt_in"
            requested = not out and (sticker_signal == "explicit_request" or media_request == "sticker")
            if not defer_feedback or authoritative_feedback is not None or out or enabled:
                self._observe(owner, actor, event_key, text, at.timestamp(),
                              authoritative_feedback=authoritative_feedback, bundle_override=(out, enabled))
            turn_flag = -1 if out else int(requested)
        else:
            if not defer_feedback or authoritative_feedback is not None:
                self._observe(owner, actor, event_key, text, at.timestamp(),
                              authoritative_feedback=authoritative_feedback)
            opt_out_now = matches(OPT_OUT, text) and not _PLAYFUL_BANTER.search(text or "")
            requested = matches(REQUEST, text) and not matches(OPT_OUT, text)
            turn_flag = 1 if requested else (-1 if (defer_feedback and authoritative_feedback is None and opt_out_now) else 0)
        with self.store.db() as db:
            db.execute("INSERT OR REPLACE INTO reaction_turns VALUES (?,?,?,?)",
                       (turn_id, owner, actor, turn_flag))

    def observe_native_feedback(self, context, *, event_id, text, at, authoritative_feedback=None):
        """Finalize deferred per-speaker sticker feedback after the Main LLM runs.

        When ``authoritative_feedback`` is supplied (e.g. from Main LLM trailing
        ``<pc_meta>``), regex ``NEGATIVE``/``POSITIVE``/``OPT_OUT`` heuristics
        never fire false strikes or flip ``auto_disabled``. When absent
        (``None``), falls back to the deterministic regex observer.
        """
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        received_at = at.timestamp() if hasattr(at, "timestamp") else float(at)
        event_key = "native:" + digest([context.key, str(event_id or "")])
        self._observe(owner, actor, event_key, text, received_at,
                      authoritative_feedback=authoritative_feedback)

    @staticmethod
    def _authoritative_sticker_signal(authoritative_feedback):
        if authoritative_feedback is None:
            return False, ""
        if authoritative_feedback is False:
            return True, ""
        if not isinstance(authoritative_feedback, Mapping):
            return False, ""
        if authoritative_feedback.get("evaluated") is True and "user_feedback" in authoritative_feedback:
            nested = authoritative_feedback.get("user_feedback")
            if nested is None:
                return True, ""
            authoritative_feedback = nested if isinstance(nested, Mapping) else {}
        if not authoritative_feedback:
            return True, ""
        target = str(authoritative_feedback.get("target") or "").strip().lower()
        if target != "sticker":
            return True, ""
        polarity = str(authoritative_feedback.get("polarity") or "").strip().lower()
        if polarity in ("pos", "positive"):
            return True, "positive"
        if polarity in ("neg", "negative"):
            return True, "negative"
        return True, ""

    def apply_authoritative_feedback(self, context, *, event_key, user_feedback, at):
        """Apply authoritative Main LLM ``user_feedback`` for sticker affinity."""
        is_authoritative, signal = self._authoritative_sticker_signal(
            {"evaluated": True, "user_feedback": user_feedback},
        )
        if not is_authoritative or not signal:
            return False
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        received_at = at.timestamp() if hasattr(at, "timestamp") else float(at)
        key = "pc-meta:" + digest([context.key, str(event_key or "")])
        with self.store.db() as db:
            if not db.execute("""INSERT OR IGNORE INTO reaction_inputs
                (owner,event_key,actor,received_at,signal) VALUES (?,?,?,?,?)""",
                (owner, key, actor, received_at, signal)).rowcount:
                return False
            self._assign_feedback(db, owner, actor, key, received_at, signal)
        return True

    def _observe(self, owner, actor, event_key, text, received_at, *, authoritative_feedback=None, bundle_override=None):
        is_authoritative, auth_signal = self._authoritative_sticker_signal(authoritative_feedback)
        if is_authoritative:
            signal = auth_signal
            # When Main LLM authoritatively evaluated this turn via <pc_meta>,
            # never flip auto_disabled via bare OPT_OUT regex unless the model
            # itself confirmed negative sticker feedback; explicit OPT_IN
            # remains non-destructive unless contradicted by negative feedback.
            out = bool(auth_signal == "negative" and matches(OPT_OUT, text))
            enabled = bool(auth_signal != "negative" and matches(OPT_IN, text))
        elif bundle_override is not None:
            out, enabled = bool(bundle_override[0]), bool(bundle_override[1])
            signal = "negative" if out else ""
        else:
            out, enabled = matches(OPT_OUT, text), matches(OPT_IN, text)
            signal = "negative" if out or matches(NEGATIVE, text) else "positive" if matches(POSITIVE, text) else ""
        with self.store.db() as db:
            if not db.execute("""INSERT OR IGNORE INTO reaction_inputs
                (owner,event_key,actor,received_at,signal) VALUES (?,?,?,?,?)""",
                (owner, event_key, actor, received_at, signal or None)).rowcount:
                return
            if out or enabled:
                db.execute("""INSERT INTO reaction_preferences VALUES (?,?,?)
                    ON CONFLICT(owner,actor) DO UPDATE SET auto_disabled=excluded.auto_disabled""",
                    (owner, actor, int(out)))
            if not signal:
                return
            self._assign_feedback(db, owner, actor, event_key, received_at, signal)

    @staticmethod
    def _assign_feedback(db, owner, actor, event_key, received_at, signal):
        if db.execute("SELECT 1 FROM reaction_deliveries WHERE owner=? AND feedback_event=?",
                      (owner, event_key)).fetchone():
            return
        target = db.execute("""SELECT batch,id,feedback_event FROM reaction_deliveries
            WHERE owner=? AND actor=? AND delivered_at<=? AND delivered_at>=?
            ORDER BY delivered_at DESC, batch DESC LIMIT 1""",
            (owner, actor, received_at, received_at - REACTION_FEEDBACK_WINDOW_SECONDS)).fetchone()
        if target is None or target["feedback_event"] is not None:
            return
        if not db.execute("""UPDATE reaction_deliveries SET feedback_event=?,feedback_signal=?
            WHERE owner=? AND id=? AND batch=? AND feedback_event IS NULL""",
            (event_key, signal, owner, target["id"], target["batch"])).rowcount:
            return
        delta = 1 if signal == "positive" else -1
        db.execute("""INSERT INTO reaction_affinity (owner,actor,id,score,positive_count,negative_count)
            VALUES (?,?,?,?,?,?) ON CONFLICT(owner,actor,id) DO UPDATE SET
            score=MIN(8,MAX(-8,score+excluded.score)),
            positive_count=positive_count+excluded.positive_count,
            negative_count=negative_count+excluded.negative_count""",
            (owner, actor, target["id"], delta, int(delta > 0), int(delta < 0)))

    def reconcile_delivery(self, owner, actor, delivered_at):
        with self.store.db() as db:
            rows = db.execute("""SELECT event_key,received_at,signal FROM reaction_inputs
                WHERE owner=? AND actor=? AND signal IS NOT NULL
                AND received_at>=? AND received_at<=?
                ORDER BY received_at,event_key""",
                (owner, actor, delivered_at, delivered_at + REACTION_FEEDBACK_WINDOW_SECONDS)).fetchall()
            for row in rows:
                self._assign_feedback(db, owner, actor, row["event_key"],
                                      row["received_at"], row["signal"])

    def state(self, context, batch_id=None):
        owner, actor = self.service.owner(context), self.actor(context)
        with self.store.db() as db:
            row = db.execute("SELECT auto_disabled FROM reaction_preferences WHERE owner=? AND actor=?",
                             (owner, actor)).fetchone()
            turn = db.execute("SELECT explicit_request FROM reaction_turns WHERE batch=? AND owner=? AND actor=?",
                              (batch_id, owner, actor)).fetchone() if batch_id else None
        turn_flag = int(turn["explicit_request"]) if turn is not None else 0
        return bool(row and row["auto_disabled"]) or (turn_flag < 0), turn_flag > 0

    def allowed(self, context, batch_id=None):
        disabled, requested = self.state(context, batch_id)
        return not disabled or requested

    def available(self, context, batch_id, settings):
        disabled, requested = self.state(context, batch_id)
        if disabled and not requested:
            return False
        if batch_id is None or requested:
            return True
        cooldown = settings["reactions_cooldown_seconds"]
        if cooldown:
            with self.store.db() as db:
                last = db.execute("SELECT MAX(delivered_at) FROM reaction_deliveries WHERE owner=?",
                                  (self.service.owner(context),)).fetchone()[0]
            if last is not None and self.service.app.now().timestamp() - last < cooldown:
                return False
        sample = int(digest(["reaction-auto.v1", batch_id])[:16], 16) / 2**64
        return sample < settings["reactions_trigger_probability"]

    def require_allowed(self, context, batch_id):
        if not self.allowed(context, batch_id):
            raise TaskError("reaction_auto_disabled", "automatic reaction images are paused for this speaker")

    def scores(self, context):
        with self.store.db() as db:
            return {row["id"]: row["score"] for row in db.execute(
                "SELECT id,score FROM reaction_affinity WHERE owner=? AND actor=?",
                (self.service.owner(context), self.actor(context)))}

    def instruction(self, context, batch_id):
        disabled, requested = self.state(context, batch_id)
        if disabled and requested:
            return "此会话平时暂停自动发表情；用户本轮明确提出请求，可仅为本轮按回应意图选图。"
        if disabled:
            return "此会话用户已要求暂停自动发表情；本轮不检索或发送图库表情。"
        return "用户对表情的评价只影响后续选图；不要把图库候选当作已发送图片。"
