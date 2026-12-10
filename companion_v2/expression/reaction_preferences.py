"""Per-speaker reaction boundaries and feedback from confirmed deliveries.

Zero-wordlist design:
- Authoritative signals come strictly from ``TurnIntentBundle``
  (``sticker_pref_signal``, ``media_request``) and Main LLM trailing
  ``<pc_meta>.user_feedback`` (``authoritative_feedback``).
- When neither authoritative source is present, this module strictly Fails Open
  (no opt-out flips, no affinity strikes) so third-party quotes like
  "朋友说别发表情包" or playful banter never misfire.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
import json

from companion_v2.decision.turn_intent_bundle import coerce_turn_intent_bundle
from companion_v2.execution.models import TaskError, digest


REACTION_FEEDBACK_WINDOW_SECONDS = 15 * 60


class ReactionPreferences:
    def __init__(self, service):
        self.service = service
        self.store = service.store
        self.messages = service.app.messages

    @staticmethod
    def actor(context):
        return digest(["reaction-speaker.v1", context.scope.key,
                       context.actor.principal.native_account_id])

    @staticmethod
    def _bundle_signals(turn_intent_bundle) -> tuple[bool, bool, bool, bool]:
        """Extract ``(has_signal, opt_out, opt_in, explicit_request)`` from ``TurnIntentBundle``."""
        bundle = coerce_turn_intent_bundle(turn_intent_bundle)
        if bundle is None or not bundle.is_authoritative:
            return False, False, False, False
        has_pref = bundle.has_head("sticker_pref_signal")
        has_media = bundle.has_head("media_request")
        if not has_pref and not has_media:
            return False, False, False, False
        sticker_signal = bundle.sticker_pref_signal if has_pref else None
        media_request = bundle.media_request if has_media else None
        opt_out = sticker_signal == "opt_out"
        opt_in = sticker_signal == "opt_in"
        explicit_request = (
            not opt_out
            and media_request != "text_only"
            and (sticker_signal == "explicit_request" or media_request == "sticker")
        )
        return True, opt_out, opt_in, explicit_request

    @staticmethod
    def _authoritative_sticker_signal(authoritative_feedback) -> tuple[bool, str, str]:
        """Extract ``(is_authoritative, affinity_signal, preference_action)`` from ``<pc_meta>``.

        ``affinity_signal`` is ``"positive" | "negative" | ""``.
        ``preference_action`` is ``"opt_out" | "opt_in" | ""``.
        """
        if authoritative_feedback is None:
            return False, "", ""
        if authoritative_feedback is False:
            return True, "", ""
        if not isinstance(authoritative_feedback, Mapping):
            return False, "", ""
        if authoritative_feedback.get("evaluated") is True and "user_feedback" in authoritative_feedback:
            nested = authoritative_feedback.get("user_feedback")
            if nested is None:
                return True, "", ""
            authoritative_feedback = nested if isinstance(nested, Mapping) else {}
        if not authoritative_feedback:
            return True, "", ""
        target = str(authoritative_feedback.get("target") or "").strip().lower()
        if target != "sticker":
            return True, "", ""
        polarity = str(authoritative_feedback.get("polarity") or "").strip().lower()
        pref_raw = (
            authoritative_feedback.get("preference")
            if authoritative_feedback.get("preference") is not None
            else authoritative_feedback.get("action")
        )
        pref_norm = str(pref_raw or "").strip().lower()
        if pref_norm in ("opt_out", "disable", "pause", "off"):
            preference = "opt_out"
        elif pref_norm in ("opt_in", "enable", "resume", "on"):
            preference = "opt_in"
        else:
            preference = ""
        if polarity in ("pos", "positive"):
            signal = "positive"
        elif polarity in ("neg", "negative"):
            signal = "negative"
        elif preference == "opt_out":
            signal = "negative"
        else:
            signal = ""
        return True, signal, preference

    def prepare(self, context, batch_id, *, turn_intent_bundle=None, authoritative_feedback=None):
        """Prepare speaker turn state strictly from authoritative signals (Fail-Open)."""
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        rows = self.messages.runtime.read_all(
            "SELECT event_key,event_json FROM conversation_inputs WHERE batch_id=? AND withdrawn=0 ORDER BY position",
            (batch_id,))
        has_bundle, out, enabled, requested = self._bundle_signals(turn_intent_bundle)
        is_auth, _auth_sig, auth_pref = self._authoritative_sticker_signal(authoritative_feedback)
        if is_auth:
            if auth_pref == "opt_out":
                out, enabled, requested = True, False, False
            elif auth_pref == "opt_in":
                out, enabled = False, True
        turn_flag = -1 if out else int(requested)

        speaker_rows = []
        for row in rows:
            event = json.loads(row["event_json"])
            if event["principal"]["native_account_id"] != context.actor.principal.native_account_id:
                continue
            speaker_rows.append((row["event_key"], datetime.fromisoformat(event["received_at"]).timestamp()))
        if speaker_rows and (has_bundle or is_auth):
            last_event_key, last_at = speaker_rows[-1]
            self._observe(
                owner,
                actor,
                last_event_key,
                "",
                last_at,
                authoritative_feedback=authoritative_feedback,
                bundle_override=(out, enabled) if has_bundle else None,
            )
        with self.store.db() as db:
            if has_bundle or is_auth:
                db.execute("INSERT OR REPLACE INTO reaction_turns VALUES (?,?,?,?)",
                           (batch_id, owner, actor, turn_flag))
            else:
                db.execute("INSERT OR IGNORE INTO reaction_turns VALUES (?,?,?,?)",
                           (batch_id, owner, actor, turn_flag))

    def prepare_native(
        self,
        context,
        turn_id,
        *,
        event_id,
        text,
        at,
        authoritative_feedback=None,
        defer_feedback=False,
        turn_intent_bundle=None,
    ):
        """Prepare native reply turn state using ``TurnIntentBundle`` / ``<pc_meta>`` (Fail-Open)."""
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        event_key = "native:" + digest([context.key, str(event_id or "")])
        received_at = at.timestamp() if hasattr(at, "timestamp") else float(at)

        has_bundle, out, enabled, requested = self._bundle_signals(turn_intent_bundle)
        is_auth, _auth_sig, auth_pref = self._authoritative_sticker_signal(authoritative_feedback)
        if is_auth:
            if auth_pref == "opt_out":
                out, enabled, requested = True, False, False
            elif auth_pref == "opt_in":
                out, enabled = False, True

        if has_bundle:
            if not defer_feedback or authoritative_feedback is not None or out or enabled:
                self._observe(
                    owner,
                    actor,
                    event_key,
                    text,
                    received_at,
                    authoritative_feedback=authoritative_feedback,
                    bundle_override=(out, enabled),
                )
            turn_flag = -1 if out else int(requested)
        else:
            if authoritative_feedback is not None:
                self._observe(
                    owner,
                    actor,
                    event_key,
                    text,
                    received_at,
                    authoritative_feedback=authoritative_feedback,
                )
            turn_flag = -1 if out else int(requested)
        with self.store.db() as db:
            if has_bundle or is_auth:
                db.execute("INSERT OR REPLACE INTO reaction_turns VALUES (?,?,?,?)",
                           (turn_id, owner, actor, turn_flag))
            else:
                db.execute("INSERT OR IGNORE INTO reaction_turns VALUES (?,?,?,?)",
                           (turn_id, owner, actor, turn_flag))

    def observe_native_feedback(
        self,
        context,
        *,
        event_id,
        text="",
        at,
        authoritative_feedback=None,
        turn_intent_bundle=None,
    ):
        """Finalize deferred per-speaker sticker feedback strictly from authoritative signals.

        When neither ``authoritative_feedback`` (``<pc_meta>.user_feedback``) nor
        ``turn_intent_bundle`` provides a sticker signal, strictly Fails Open without
        ever running regex heuristics.
        """
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        received_at = at.timestamp() if hasattr(at, "timestamp") else float(at)
        event_key = "native:" + digest([context.key, str(event_id or "")])
        has_bundle, out, enabled, _req = self._bundle_signals(turn_intent_bundle)
        self._observe(
            owner,
            actor,
            event_key,
            text,
            received_at,
            authoritative_feedback=authoritative_feedback,
            bundle_override=(out, enabled) if has_bundle else None,
        )

    def apply_authoritative_feedback(self, context, *, event_key, user_feedback, at):
        """Apply authoritative Main LLM ``user_feedback`` for sticker affinity & opt-in/out."""
        is_authoritative, signal, preference = self._authoritative_sticker_signal(
            {"evaluated": True, "user_feedback": user_feedback},
        )
        if not is_authoritative or (not signal and not preference):
            return False
        self.service.check(context)
        owner, actor = self.service.owner(context), self.actor(context)
        received_at = at.timestamp() if hasattr(at, "timestamp") else float(at)
        key = "pc-meta:" + digest([context.key, str(event_key or "")])
        out = preference == "opt_out"
        enabled = preference == "opt_in"
        with self.store.db() as db:
            if not db.execute("""INSERT OR IGNORE INTO reaction_inputs
                (owner,event_key,actor,received_at,signal) VALUES (?,?,?,?,?)""",
                (owner, key, actor, received_at, signal or None)).rowcount:
                return False
            if out or enabled:
                db.execute("""INSERT INTO reaction_preferences VALUES (?,?,?)
                    ON CONFLICT(owner,actor) DO UPDATE SET auto_disabled=excluded.auto_disabled""",
                    (owner, actor, int(out)))
            if signal:
                self._assign_feedback(db, owner, actor, key, received_at, signal)
        return True

    def _observe(
        self,
        owner,
        actor,
        event_key,
        text,
        received_at,
        *,
        authoritative_feedback=None,
        bundle_override=None,
        turn_intent_bundle=None,
    ):
        del text  # Zero-wordlist: raw utterance text is never regex-matched here.
        is_authoritative, auth_signal, auth_pref = self._authoritative_sticker_signal(authoritative_feedback)
        if bundle_override is None and turn_intent_bundle is not None:
            has_bundle, b_out, b_enabled, _b_req = self._bundle_signals(turn_intent_bundle)
            if has_bundle:
                bundle_override = (b_out, b_enabled)

        out = False
        enabled = False
        signal = ""
        if is_authoritative:
            signal = auth_signal
            if auth_pref == "opt_out":
                out = True
            elif auth_pref == "opt_in":
                enabled = True
            elif bundle_override is not None:
                # Authoritative <pc_meta> without an explicit opt-out/opt-in override
                # honors opt_in and honors opt_out only when consistent with negative feedback.
                b_out, b_enabled = bool(bundle_override[0]), bool(bundle_override[1])
                out = bool(b_out and auth_signal == "negative")
                enabled = bool(b_enabled and auth_signal != "negative")
        elif bundle_override is not None:
            out, enabled = bool(bundle_override[0]), bool(bundle_override[1])
            signal = "negative" if out else ""
        else:
            # Strict Fail-Open: no authoritative bundle or <pc_meta> feedback -> no-op.
            return

        if not (out or enabled or signal):
            return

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
