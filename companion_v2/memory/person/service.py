"""Acquaintance cards on the shared memory store: counting, names and bounded views.

The card is a memory_views row under the person owner. Counting joins the
original intake transaction and stays idempotent per event, because replays
return before the input row is inserted again. Names are recorded by the host
from the authenticated OneBot event; nothing here reads V1 data or trusts
content-provided identity.
"""

import json

from companion_v2.conversation.foreground import ContextContribution, ContributionState
from companion_v2.execution.models import TaskError, encode, require, stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.memory.models import text
from .access import OWNER, card_id, owner_for_subject, owner_key, resolve_subject
from .models import KIND, MAX_GROUP_CARDS, aggregate, bind_route, clean_name, count_input, display_name, empty_document, known_names, legacy_nickname


UPSERT = """INSERT INTO memory_views VALUES (?, ?, ?, ?, 'active', ?, ?, ?)
    ON CONFLICT(view_id) DO UPDATE SET revision = excluded.revision,
        document_json = excluded.document_json, updated_at = excluded.updated_at"""


class PersonAcquaintance:
    def __init__(self, runtime, tasks):
        self.runtime, self.tasks = runtime, tasks
        self.settings = None  # Attached by the composition root; absence keeps the feature off.

    def available(self, context):
        if self.settings is None:
            return False
        try:
            return bool(self.settings.read(context).get("person.acquaintance_enabled"))
        except Exception:
            return False

    def check(self, context, *, at=None):
        at = at or self.tasks.now()
        require(self.tasks.check_context_access(context, action="conversation.reply", observed_at=at))
        require(self.tasks.identity.authorize(context.actor, scope=context.scope, capability="text", observed_at=at))

    # -- intake -------------------------------------------------------------

    def intake_observer(self, context):
        """Resolve once per admitted message whether counting participates, so the
        configuration read stays outside the intake transaction."""
        if not self.available(context):
            return None
        return self.observe if self.settings.read(context).get(
            "person.learning.acquaintance_learning_enabled", True) else None

    def observe(self, context, event, connection):
        """Count one admitted input. Optional derived data never rejects intake."""
        owner = owner_key(context)
        identifier = card_id(owner)
        row = connection.execute("SELECT revision, document_json FROM memory_views WHERE view_id = ? AND kind = ?",
                                 (identifier, KIND)).fetchone()
        document = json.loads(row["document_json"]) if row is not None else empty_document()
        bind_route(document, context)
        count_input(document, context.scope, stamp(event.received_at), event.received_at.date().isoformat())
        connection.execute(UPSERT, (identifier, owner, KIND, row["revision"] + 1 if row is not None else 1,
                                    encode(document), encode({"owner": OWNER}), stamp(self.tasks.now())))

    # -- platform names -----------------------------------------------------

    def record_platform_names(self, context, *, group_id=None, nickname=None, card=None):
        """Store host-captured platform display names, bumping the card only when
        a value actually changes so routine messages do not churn revisions."""
        if self.settings is None:
            return
        nickname, card = clean_name(nickname), clean_name(card)
        if nickname is None and card is None:
            return
        owner = owner_key(context)
        with self.runtime.transaction() as connection:
            identifier = card_id(owner)
            row = connection.execute("SELECT revision, document_json FROM memory_views WHERE view_id = ? AND kind = ?",
                                     (identifier, KIND)).fetchone()
            document = json.loads(row["document_json"]) if row is not None else empty_document()
            bind_route(document, context)
            now = stamp(self.tasks.now())
            events = document.get("display_name_events")
            if not isinstance(events, list):
                events = []
                document["display_name_events"] = events
            changed = False
            if nickname and nickname != document["platform_nickname"]:
                if document["platform_nickname"]:
                    events.insert(0, {"at": now, "kind": "platform_nickname",
                                      "old": document["platform_nickname"], "new": nickname})
                document["platform_nickname"] = nickname
                document["nickname_updated_at"] = now
                changed = True
            if group_id is not None and card:
                cards = document["group_cards"]
                current = cards.get(group_id)
                if current is None or current["card"] != card:
                    if current is None and len(cards) >= MAX_GROUP_CARDS:
                        cards.pop(min(cards, key=lambda key: cards[key]["updated_at"]))
                    if current is not None and current["card"]:
                        events.insert(0, {"at": now, "kind": "group_card", "group_id": group_id,
                                          "old": current["card"], "new": card})
                    cards[group_id] = {"card": card, "updated_at": now}
                    changed = True
            if not changed:
                return
            document["display_name_events"] = events[:16]
            connection.execute(UPSERT, (identifier, owner, KIND, row["revision"] + 1 if row is not None else 1,
                                        encode(document), encode({"owner": OWNER}), stamp(self.tasks.now())))

    # -- reads ---------------------------------------------------------------

    def row(self, owner):
        return self.runtime.read_one("SELECT * FROM memory_views WHERE view_id = ? AND owner_key = ? AND kind = ?",
                                     (card_id(owner), owner, KIND))

    def projection(self, context, document, *, budget, with_contexts=False):
        is_group = context.scope.kind is ScopeKind.GROUP
        name, basis = display_name(document, context.scope)
        summary = aggregate(document, scope=context.scope)
        legacy = None if is_group else legacy_nickname(document)
        events = [entry for entry in (document.get("display_name_events") or ())
                  if isinstance(entry, dict) and entry.get("new")
                  and (not is_group or entry.get("kind") in ("platform_nickname", "group_card"))]
        payload = {"native_account_id": document.get("native_account_id"),
                   "display_name": name, "name_basis": basis,
                   "address_name": legacy, "address_basis": "legacy_private_contact" if legacy else None,
                   "known_names": list(known_names(document, context.scope)),
                   "recent_renames": [{key: entry.get(key) for key in ("at", "kind", "old", "new")}
                                      for entry in events[:3]],
                   "msg_count": summary["msg_count"],
                   "active_days": summary["active_days"], "first_seen": summary["first_seen"],
                   "last_seen": summary["last_seen"]}
        if with_contexts:
            payload["contexts"] = {
                key: {"msg_count": entry["msg_count"], "active_days": entry["active_days"],
                      "last_seen": entry["last_seen"]}
                for key, entry in sorted(document["contexts"].items())
                if not is_group or key != "private"
            }
        while len(encode(payload).encode("utf-8")) > budget and payload:
            for key in ("contexts", "recent_renames", "known_names", "first_seen", "last_seen",
                        "address_basis", "msg_count", "active_days"):
                if key in payload:
                    del payload[key]
                    break
            else:
                break
        return payload

    def capture(self, context, at):
        material = self.card_contribution(context, at)
        return {"version": 1, "context_key": context.key,
                "payload": material.payload if material is not None else None}

    @staticmethod
    def validate_snapshot(snapshot, context):
        if (type(snapshot) is not dict or set(snapshot) != {"version", "context_key", "payload"}
                or snapshot["version"] != 1 or snapshot["context_key"] != context.key
                or snapshot["payload"] is not None and (type(snapshot["payload"]) is not str
                    or len(snapshot["payload"].encode("utf-8")) > 4096)):
            raise TaskError("acquaintance_snapshot_invalid", "card must retain its original conversation")

    def card_contribution(self, context, at, *, snapshot=None):
        """The current speaker's bounded card, or None when the feature has
        nothing to say. A failed optional check only drops the card."""
        if not self.available(context):
            return None
        try:
            self.check(context, at=at)
        except TaskError:
            return None
        if snapshot is not None:
            self.validate_snapshot(snapshot, context)
            if snapshot["payload"] is None:
                return None
            # Intake may advance counters while a tool is running. This card
            # describes what the sealed turn saw; access is still checked above.
            return ContextContribution("person-speaker-card", OWNER, "current_person_card",
                                       ContributionState.READY, snapshot["payload"])
        row = self.row(owner_key(context))
        if row is None or row["state"] != "active":
            return None
        payload = self.projection(context, json.loads(row["document_json"]),
                                  budget=self.settings.read(context)["person.acquaintance_card_chars"])
        return ContextContribution("person-speaker-card", OWNER, "current_person_card",
                                   ContributionState.READY, encode(payload))

    def private_contact(self, context, at):
        """True when this group speaker also has a private context with the role.

        This is a boolean identity link only.  Private text, private timing and
        the relationship memory itself stay outside the group audience.
        """
        if context.scope.kind is not ScopeKind.GROUP or not self.available(context):
            return False
        try:
            self.check(context, at=at)
        except TaskError:
            return False
        row = self.row(owner_key(context))
        if row is None or row["state"] != "active":
            return False
        document = json.loads(row["document_json"])
        return bool(document.get("contexts", {}).get("private") or document.get("legacy_private_contact"))

    def speaker_name(self, context, at=None):
        """The display name for one already authorized speaker, or None.

        Group history needs the name attached to the same account that authored
        the message; the caller must never infer a name from another speaker.
        """
        if not self.available(context):
            return None
        try:
            if at is not None:
                self.check(context, at=at)
        except TaskError:
            return None
        row = self.row(owner_key(context))
        if row is None or row["state"] != "active":
            return None
        name, _ = display_name(json.loads(row["document_json"]), context.scope)
        return name

    # -- model tool ----------------------------------------------------------

    def recall(self, context, speaker_id=None):
        """Project one member's card for the current conversation. The default
        subject is the current speaker; a number must resolve through the
        trusted binding table."""
        self.check(context)
        if not self.available(context):
            return {"state": "disabled"}
        if speaker_id is None:
            subject_id = context.actor.subject.subject_id
            native = context.actor.principal.native_account_id
        else:
            speaker = text(speaker_id, "speaker_id", 32)
            if not speaker.isdigit():
                raise TaskError("acquaintance_member_unknown", "speaker references use native account numbers")
            subject_id = resolve_subject(self.runtime, context, speaker)
            native = speaker
        row = self.row(owner_for_subject(context, subject_id))
        if row is None or row["state"] != "active":
            return {"speaker_id": native, "state": "unacquainted"}
        document = json.loads(row["document_json"])
        is_group = context.scope.kind is ScopeKind.GROUP
        cross_member = subject_id != context.actor.subject.subject_id
        if is_group:
            public_contexts = {k: v for k, v in (document.get("contexts") or {}).items() if k != "private"}
            current_group_card = (document.get("group_cards") or {}).get(context.scope.native_scope_id)
            if cross_member and not public_contexts and current_group_card is None:
                # Never disclose that another member has a private-only chat with this role.
                return {"speaker_id": native, "state": "unacquainted"}
        budget = self.settings.read(context)["person.acquaintance_card_chars"] if self.settings is not None else 1024
        payload = self.projection(context, document, budget=budget, with_contexts=True)
        if is_group:
            if isinstance(payload.get("contexts"), dict):
                payload["contexts"].pop("private", None)
                if cross_member:
                    current_group_key = "group:" + context.scope.native_scope_id
                    if current_group_key in payload["contexts"]:
                        payload["contexts"] = {current_group_key: payload["contexts"][current_group_key]}
            payload["address_name"] = None
            payload["address_basis"] = None
        return {"speaker_id": native, "state": "known", **payload}


def _sanitize_public_clue_text(value, *, max_graphemes: int = 48) -> str:
    if not isinstance(value, str):
        return ""
    from companion_v2.foundation.display_names import sanitize_display_name, truncate_graphemes

    escaped = value.replace("<", "&lt;").replace(">", "&gt;")
    cleaned = sanitize_display_name(escaped, max_graphemes=max_graphemes)
    if not cleaned:
        return ""
    return truncate_graphemes(cleaned.replace("<", "&lt;").replace(">", "&gt;"), max_graphemes)


def read_group_person_clues(
    runtime,
    group_id: str,
    user_ids=None,
    *,
    platform: str,
    account_id: str,
    bot_id: str,
    role_id: str,
    include_msg_count: bool = False,
) -> dict[str, dict]:
    """Read strictly group-public person clues from ``person.acquaintance.v1``.

    Only returns accounts with observed activity or a group card in ``group_id``.
    Private-chat weights, private notes, private tags, ``legacy_private_contact``,
    and ``contexts["private"]`` are NEVER read or returned.
    """
    gid = str(group_id or "").strip()
    if runtime is None or not gid or not all((platform, account_id, bot_id, role_id)):
        return {}
    expected_route = {"installation_id": runtime.installation_id, "platform": platform,
                      "account_id": account_id, "bot_id": bot_id, "role_id": role_id}
    allowed_ids = None
    if user_ids is not None:
        allowed_ids = {str(uid).strip() for uid in user_ids if str(uid or "").strip()}
        if not allowed_ids:
            return {}
    ctx_key = "group:" + gid
    try:
        rows = runtime.read_all(
            "SELECT document_json, updated_at FROM memory_views WHERE kind = ? AND state = 'active'",
            (KIND,),
        )
    except Exception:
        return {}

    merged: dict[str, tuple[tuple[int, int, str], dict]] = {}
    for row in rows or ():
        try:
            document = json.loads(row["document_json"])
        except (TypeError, ValueError):
            continue
        if not isinstance(document, dict):
            continue
        route = document.get("route")
        if not isinstance(route, dict) or any(route.get(key) != value for key, value in expected_route.items()):
            continue
        uid = str(document.get("native_account_id") or "").strip()
        if not uid:
            continue
        if allowed_ids is not None and uid not in allowed_ids:
            continue
        contexts = document.get("contexts")
        contexts = contexts if isinstance(contexts, dict) else {}
        group_entry = contexts.get(ctx_key)
        group_cards = document.get("group_cards")
        group_cards = group_cards if isinstance(group_cards, dict) else {}
        card_entry = group_cards.get(gid)
        # Strict group isolation: private-only users (or users only seen in other groups)
        # are NEVER disclosed in this group.
        if not isinstance(group_entry, dict) and not isinstance(card_entry, dict):
            continue

        group_active_days = int(group_entry.get("active_days") or 0) if isinstance(group_entry, dict) else 0
        group_msg_count = int(group_entry.get("msg_count") or 0) if isinstance(group_entry, dict) else 0
        platform_nick = _sanitize_public_clue_text(document.get("platform_nickname") or "")
        group_card = _sanitize_public_clue_text(
            card_entry.get("card") if isinstance(card_entry, dict) else ""
        )

        renames = []
        known: list[str] = []
        for candidate in (group_card, platform_nick):
            if candidate and candidate not in known:
                known.append(candidate)

        raw_events = document.get("display_name_events")
        if isinstance(raw_events, list):
            for ev in raw_events:
                if not isinstance(ev, dict):
                    continue
                ev_kind = str(ev.get("kind") or "")
                if ev_kind == "platform_nickname":
                    pass
                elif ev_kind == "group_card" and str(ev.get("group_id") or "") == gid:
                    pass
                else:
                    continue
                old_val = _sanitize_public_clue_text(ev.get("old") or "")
                new_val = _sanitize_public_clue_text(ev.get("new") or "")
                if not new_val:
                    continue
                for candidate in (new_val, old_val):
                    if candidate and candidate not in known and len(known) < 8:
                        known.append(candidate)
                if len(renames) < 3:
                    renames.append({
                        "at": str(ev.get("at") or ""),
                        "kind": ev_kind,
                        "old": old_val,
                        "new": new_val,
                    })

        clue: dict = {
            "admin_nickname": "",  # Administrator labels can originate in private cards.
            "platform_nickname": platform_nick,
            "group_card": group_card,
            "known_names": known[:8],
            "recent_renames": renames,
            "group_active_days": max(0, group_active_days),
        }
        if include_msg_count:
            clue["group_msg_count"] = max(0, group_msg_count)

        rank = (group_active_days, group_msg_count, str(row["updated_at"] or ""))
        existing = merged.get(uid)
        if existing is None or rank > existing[0]:
            if existing is not None:
                for prev_name in existing[1].get("known_names") or ():
                    if prev_name and prev_name not in clue["known_names"] and len(clue["known_names"]) < 8:
                        clue["known_names"].append(prev_name)
            merged[uid] = (rank, clue)
        else:
            prev_known = existing[1].get("known_names") or []
            for extra_name in clue["known_names"]:
                if extra_name and extra_name not in prev_known and len(prev_known) < 8:
                    prev_known.append(extra_name)

    return {uid: item[1] for uid, item in merged.items()}
