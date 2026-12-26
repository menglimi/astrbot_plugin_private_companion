"""V1-style literal repeat actions, durably decided before native sending."""

from collections.abc import Sequence
import json
import random

from companion_v2.execution.models import TaskError, digest, stamp
from companion_v2.memory.group.access import owner_key
from .group_interjection import day_key
from .group_observation import parse_moment
from .group_timing import repeat_signature
from .participation import parse_interrupt_text_pool
from .reset import boundary


PREFIX = "conversation.group_repeat_actions.v1:"
PREWARM_PREFIX = "conversation.group_repeat_prewarm.v1:"
EVENT_RETENTION_SECONDS = 7 * 24 * 3600
MAX_EVENT_RECORDS_PER_GROUP = 200
MAX_RECENT_INTERRUPTS = 6
PREWARM_MIN_LINES = 12
PREWARM_MAX_LINES = 16


def _clean_interrupt_line(text: object) -> str:
    if type(text) is not str:
        return ""
    compact = " ".join(text.replace("\r", " ").replace("\n", " ").split()).strip()
    return compact[:80]


def choose_non_repeating_line(
    pool: Sequence[str],
    recent: Sequence[str] = (),
    *,
    burst_signature: str = "",
    rng=None,
) -> str:
    """Pick an interrupt line that avoids recent repeats and echoing the burst.

    - Never repeats the immediately preceding line (``recent[-1]``) when any
      other alternative exists.
    - Excludes the entire ``recent`` ring (last 6) whenever non-recent lines
      remain available.
    - Avoids lines whose ``repeat_signature`` echoes ``burst_signature`` when
      non-echo alternatives exist.
    """
    unique_pool: list[str] = []
    for raw in pool or ():
        line = _clean_interrupt_line(raw)
        if line and line not in unique_pool:
            unique_pool.append(line)
    if not unique_pool:
        return ""
    picker = rng if rng is not None else random
    non_echo = (
        [line for line in unique_pool if repeat_signature(line) != burst_signature]
        if burst_signature
        else unique_pool
    )
    eligible = non_echo or unique_pool
    if len(eligible) == 1:
        return eligible[0]
    cleaned_recent = [_clean_interrupt_line(item) for item in (recent or ()) if _clean_interrupt_line(item)]
    recent_set = set(cleaned_recent)
    fresh = [line for line in eligible if line not in recent_set]
    if fresh:
        return picker.choice(fresh)
    last_used = cleaned_recent[-1] if cleaned_recent else ""
    not_immediate = [line for line in eligible if line != last_used]
    return picker.choice(not_immediate or eligible)


class GroupRepeatActions:
    """Only follow or interrupt; a skipped draw never opens a model reply."""

    def __init__(self, runtime):
        self.runtime = runtime

    def _key(self, context, event_id=None):
        key = PREFIX + owner_key(context)
        return key if event_id is None else key + ":event:" + digest(event_id)

    @staticmethod
    def _prewarm_key(context, *, persona_hash: str) -> str:
        role_key = getattr(getattr(context, "role_binding", None), "role", None)
        role_id = getattr(role_key, "key", None) or str(role_key or "default")
        install_id = getattr(getattr(context, "scope", None), "installation_id", "default")
        return PREWARM_PREFIX + digest([install_id, role_id, str(persona_hash or "")])

    @staticmethod
    def _normalized_recent(state) -> list[str]:
        raw = state.get("recent_interrupts") if isinstance(state, dict) else None
        if not isinstance(raw, list):
            return []
        cleaned: list[str] = []
        for item in raw:
            line = _clean_interrupt_line(item)
            if line:
                cleaned = [x for x in cleaned if x != line]
                cleaned.append(line)
        return cleaned[-MAX_RECENT_INTERRUPTS:]

    @classmethod
    def _append_recent(cls, state, text: str) -> list[str]:
        line = _clean_interrupt_line(text)
        ring = cls._normalized_recent(state)
        if not line:
            state["recent_interrupts"] = ring
            return ring
        ring = [item for item in ring if item != line]
        ring.append(line)
        ring = ring[-MAX_RECENT_INTERRUPTS:]
        state["recent_interrupts"] = ring
        return ring

    @staticmethod
    def _load(connection, key):
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else None

    @staticmethod
    def _save(connection, key, record):
        connection.execute("""INSERT INTO runtime_metadata(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value""",
            (key, json.dumps(record, ensure_ascii=False, sort_keys=True)))

    @staticmethod
    def _prune_event_ring(connection, state, current_key, at):
        """Maintain a bounded 7-day / max-200 sliding ring of repeat event rows."""
        ring = [
            item for item in (state.get("event_keys") or [])
            if isinstance(item, dict) and isinstance(item.get("key"), str) and item["key"]
        ]
        ring = [item for item in ring if item["key"] != current_key]
        ring.append({"key": current_key, "at": stamp(at)})
        kept = []
        evict = []
        for item in ring:
            recorded = parse_moment(item.get("at"))
            if (item["key"] != current_key and recorded is not None
                    and (at - recorded).total_seconds() > EVENT_RETENTION_SECONDS):
                evict.append(item["key"])
            else:
                kept.append(item)
        if len(kept) > MAX_EVENT_RECORDS_PER_GROUP:
            overflow = len(kept) - MAX_EVENT_RECORDS_PER_GROUP
            evict.extend(item["key"] for item in kept[:overflow] if item["key"] != current_key)
            kept = kept[overflow:]
        for obsolete in evict:
            connection.execute("DELETE FROM runtime_metadata WHERE key = ?", (obsolete,))
        state["event_keys"] = kept

    def read(self, context, event_id):
        with self.runtime.transaction() as connection:
            return self._load(connection, self._key(context, event_id))

    def recent_interrupts(self, context) -> tuple[str, ...]:
        with self.runtime.transaction() as connection:
            state = self._load(connection, self._key(context)) or {}
            return tuple(self._normalized_recent(state))

    def record_interrupt_used(self, context, text: str) -> tuple[str, ...]:
        with self.runtime.transaction() as connection:
            key = self._key(context)
            state = self._load(connection, key) or {"day": "", "used_today": 0, "burst": {}, "reset": None}
            ring = self._append_recent(state, text)
            self._save(connection, key, state)
            return tuple(ring)

    def can_prefetch(self, context, *, at, burst_signature: str, settings, used_today: int, timezone_name: str) -> bool:
        """Read-only check whether this group still has daily quota and has not acted on this burst."""
        limit = int(settings.get("group_interject_max_daily", 0) or 0)
        if limit <= 0 or used_today >= limit:
            return False
        with self.runtime.transaction() as connection:
            state = self._load(connection, self._key(context)) or {"day": "", "used_today": 0, "burst": {}, "reset": None}
            reset = boundary(self.runtime, context.scope)
            reset_at = reset["reset_at"] if reset else None
            state_used = state.get("used_today", 0)
            state_burst = state.get("burst") or {}
            if state.get("reset") != reset_at:
                state_used = 0
                state_burst = {}
            day = day_key(at, timezone_name)
            if state.get("day") != day:
                state_used = 0
            if state_used + used_today >= limit:
                return False
            if state_burst.get("signature") == burst_signature and state_burst.get("acted"):
                last = parse_moment(state_burst.get("last_at"))
                if last is not None and 0 <= (at - last).total_seconds() <= settings["group_repeat_window_seconds"]:
                    return False
            return True

    def prewarm_status(self, context, *, persona_hash: str) -> dict:
        key = self._prewarm_key(context, persona_hash=persona_hash)
        with self.runtime.transaction() as connection:
            doc = self._load(connection, key) or {}
        if doc.get("persona_hash") != persona_hash:
            return {"lines": (), "remaining": 0, "initial_count": 0, "needs_refill": True}
        lines = tuple(
            line for line in (_clean_interrupt_line(item) for item in (doc.get("lines") or ()))
            if line
        )
        initial = max(len(lines), int(doc.get("initial_count") or 0))
        half_mark = max(1, initial // 2) if initial > 0 else 1
        needs_refill = len(lines) == 0 or len(lines) <= half_mark
        return {"lines": lines, "remaining": len(lines), "initial_count": initial, "needs_refill": needs_refill}

    def save_prewarm_pool(self, context, lines: Sequence[str], *, persona_hash: str, at) -> tuple[str, ...]:
        cleaned: list[str] = []
        for raw in lines or ():
            line = _clean_interrupt_line(raw)
            if line and line not in cleaned:
                cleaned.append(line)
            if len(cleaned) >= PREWARM_MAX_LINES:
                break
        if not cleaned:
            return ()
        key = self._prewarm_key(context, persona_hash=persona_hash)
        record = {
            "persona_hash": str(persona_hash or ""),
            "lines": cleaned,
            "initial_count": len(cleaned),
            "updated_at": stamp(at),
        }
        with self.runtime.transaction() as connection:
            self._save(connection, key, record)
        return tuple(cleaned)

    def pop_prewarm_line(
        self,
        context,
        *,
        persona_hash: str,
        burst_signature: str = "",
        recent: Sequence[str] = (),
        rng=None,
    ) -> tuple[str, bool]:
        """Pop one unused non-repeating, non-echo line from the prewarmed persona pool.

        Returns ``(chosen_line, needs_refill)`` where ``needs_refill`` becomes True
        once remaining unused lines drop to or below half the initial pool size.
        """
        key = self._prewarm_key(context, persona_hash=persona_hash)
        with self.runtime.transaction() as connection:
            doc = self._load(connection, key)
            if not isinstance(doc, dict) or doc.get("persona_hash") != persona_hash:
                return "", True
            lines = [
                line for line in (_clean_interrupt_line(item) for item in (doc.get("lines") or ()))
                if line
            ]
            if not lines:
                return "", True
            non_echo = [line for line in lines if not burst_signature or repeat_signature(line) != burst_signature]
            if not non_echo:
                return "", True
            chosen = choose_non_repeating_line(non_echo, recent, burst_signature=burst_signature, rng=rng)
            remaining = [line for line in lines if line != chosen]
            initial = max(len(lines), int(doc.get("initial_count") or len(lines)))
            doc["lines"] = remaining
            doc["initial_count"] = initial
            self._save(connection, key, doc)
            half_mark = max(1, initial // 2)
            return chosen, len(remaining) <= half_mark

    def plan(self, context, event_id, text, *, at, burst, settings, used_today, timezone_name):
        """Draw once per event; used_today counts other autonomous replies.

        Successful and uncertain repeat sends reserve their own shared daily
        quota. Separate durable event rows prevent observation eviction from
        making an old uncertain send eligible for replay.
        """
        fingerprint = digest([context.key, event_id, text])
        with self.runtime.transaction() as connection:
            key, operation_key = self._key(context), self._key(context, event_id)
            saved = self._load(connection, operation_key)
            if saved is not None:
                if saved["fingerprint"] != fingerprint:
                    raise TaskError("group_repeat_event_changed", "the original repeat event changed")
                return dict(saved)
            state = self._load(connection, key) or {"day": "", "used_today": 0, "burst": {}, "reset": None}
            reset = boundary(self.runtime, context.scope)
            reset_at = reset["reset_at"] if reset else None
            if state["reset"] != reset_at:
                state.update(used_today=0, burst={}, reset=reset_at)
            day = day_key(at, timezone_name)
            if state["day"] != day:
                state["day"], state["used_today"] = day, 0
            operation = {"event_id": event_id, "fingerprint": fingerprint, "day": day, "reset": reset_at,
                         "action": "", "text": "", "image_path": "", "signature": "",
                         "state": "skipped", "reason": "repeat_no_burst"}
            count = (burst["distinct"] if settings["group_repeat_count_distinct_users_only"] else burst["count"]) if burst else 0
            if settings["enable_group_repeat_follow"] and burst and count >= settings["group_repeat_trigger_threshold"]:
                previous = state["burst"]
                last = parse_moment(previous.get("last_at"))
                same = (previous.get("signature") == burst["signature"] and last is not None
                        and 0 <= (at - last).total_seconds() <= settings["group_repeat_window_seconds"]
                        and burst["first_at"] <= last
                        and (not previous.get("last_event_id")
                             or previous["last_event_id"] in burst.get("event_ids", ())))
                if not same:
                    previous = {"signature": burst["signature"], "acted": False, "speakers": [],
                                "follow": settings["group_repeat_follow_probability"],
                                "interrupt": settings["group_repeat_interrupt_probability"]}
                new_speaker = context.actor.principal.native_account_id not in previous["speakers"]
                previous.update(last_at=stamp(at), last_event_id=event_id, speakers=list(burst["speakers"]))
                state["burst"] = previous
                operation["signature"] = burst["signature"]
                limit = settings["group_interject_max_daily"]
                if previous["acted"]:
                    operation["reason"] = "repeat_already_acted"
                elif limit <= 0 or state["used_today"] + used_today >= limit:
                    operation["reason"] = "repeat_daily_cap"
                else:
                    follow, interrupt = min(0.85, previous["follow"]), min(0.85, previous["interrupt"])
                    roll = random.random()
                    if roll >= min(0.95, follow + interrupt):
                        if not settings["group_repeat_count_distinct_users_only"] or new_speaker:
                            step = settings["group_repeat_interrupt_probability_step"]
                            previous["follow"], previous["interrupt"] = min(0.85, follow + step), min(0.85, interrupt + step)
                        operation["reason"] = "repeat_probability_skip"
                    else:
                        previous["acted"] = True
                        action = "interrupt" if roll < interrupt else "follow"
                        recent_ring = self._normalized_recent(state)
                        if action == "interrupt":
                            pool = parse_interrupt_text_pool(settings["group_repeat_interrupt_text"])
                            chosen_text = choose_non_repeating_line(
                                pool, recent_ring, burst_signature=burst["signature"],
                            ) or _clean_interrupt_line(settings["group_repeat_interrupt_text"])
                        else:
                            chosen_text = text
                        operation.update(
                            action=action,
                            state="planned",
                            reason="repeat_" + action,
                            text=chosen_text,
                            image_path=settings["group_repeat_interrupt_image_path"] if action == "interrupt" else "",
                            mode=str(settings.get("group_repeat_interrupt_mode") or "pool"),
                        )
            self._prune_event_ring(connection, state, operation_key, at)
            self._save(connection, key, state)
            self._save(connection, operation_key, operation)
            return dict(operation)

    def update_planned_action(
        self,
        context,
        event_id,
        *,
        action: str | None = None,
        text: str | None = None,
        image_path: str | None = None,
        reason: str | None = None,
    ) -> dict | None:
        """Update a planned repeat operation before ``begin()`` reserves quota."""
        with self.runtime.transaction() as connection:
            operation_key = self._key(context, event_id)
            saved = self._load(connection, operation_key)
            if saved is None or saved.get("state") != "planned":
                return None
            if action is not None:
                saved["action"] = str(action)
            if text is not None:
                saved["text"] = str(text)
            if image_path is not None:
                saved["image_path"] = str(image_path)
            if reason is not None:
                saved["reason"] = str(reason)
            self._save(connection, operation_key, saved)
            return dict(saved)

    def skip(self, context, event_id, *, reason="laya_repeat_skip_serious", release_burst: bool = False) -> bool:
        """Transition a planned repeat operation cleanly into skipped without consuming quota."""
        with self.runtime.transaction() as connection:
            key, operation_key = self._key(context), self._key(context, event_id)
            saved = self._load(connection, operation_key)
            if saved is None or saved.get("state") != "planned":
                return False
            saved.update(state="skipped", reason=str(reason or "repeat_skipped"))
            self._save(connection, operation_key, saved)
            if release_burst:
                state = self._load(connection, key)
                if isinstance(state, dict) and isinstance(state.get("burst"), dict):
                    if state["burst"].get("signature") == saved.get("signature"):
                        state["burst"]["acted"] = False
                        self._save(connection, key, state)
            return True

    def begin(self, context, event_id, *, used_today, limit):
        """Claim once and reserve quota; started or unknown sends never replay."""
        with self.runtime.transaction() as connection:
            key, operation_key = self._key(context), self._key(context, event_id)
            state, saved = self._load(connection, key), self._load(connection, operation_key)
            if saved is None or saved["state"] != "planned":
                return False
            reset = boundary(self.runtime, context.scope)
            reset_at = reset["reset_at"] if reset else None
            if (state["day"] != saved["day"] or reset_at != saved["reset"]
                    or limit <= 0 or state["used_today"] + used_today >= limit):
                saved.update(state="skipped", reason="repeat_budget_or_window_changed")
                self._save(connection, operation_key, saved)
                return False
            saved["state"] = "started"
            state["used_today"] += 1
            self._save(connection, key, state)
            self._save(connection, operation_key, saved)
            return True

    def finish(self, context, event_id, *, state):
        if state not in ("returned", "unknown"):
            raise ValueError("invalid repeat send outcome")
        with self.runtime.transaction() as connection:
            group_key, key = self._key(context), self._key(context, event_id)
            saved = self._load(connection, key)
            if saved is not None and saved["state"] == "started":
                saved["state"] = state
                self._save(connection, key, saved)
                if state == "returned" and saved.get("action") == "interrupt" and saved.get("text"):
                    group_state = self._load(connection, group_key) or {
                        "day": "", "used_today": 0, "burst": {}, "reset": None,
                    }
                    self._append_recent(group_state, saved["text"])
                    self._save(connection, group_key, group_state)
