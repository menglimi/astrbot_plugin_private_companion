"""Pressure-aware topic admission for group replies.

High-pressure groups do not queue one question; several topics arrive while the
role is still answering the previous one.  This gate keeps a bounded topic
backlog per group, spends a reply only on topics that are cheap to close, and
lets the rest expire silently — the unanswered backlog is the debounce.

It is opt-in through the existing high-intensity closeout switch so ordinary
groups keep their current reply rate.  Selection is heuristic, no extra model
call: explicit addresses, short/clear questions score high; long or ambiguous
questions score low.  The gate also caps how many topics may be answered inside
the air-guard window, gives repeatedly skipped topics a forced turn, and applies
a small close-out feedback penalty when the same sender immediately continues
the same kind of topic after an answer.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

from companion_v2.execution.models import digest

PREFIX = "group.topic-gate.v1:"
MAX_PENDING = 8
MAX_SKIP_TRACKED = 64
TTL_SECONDS = 90
FEEDBACK_SECONDS = 45
ADDRESSED = frozenset((
    "mention", "native_wakeup", "quoted_reply", "native_quote", "direct_word",
    "active_follow_up", "reply_follow_up",
))
_TOPIC_NORM_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def topic_cluster_key(reason: str, text: str, *, sender: str = "", topic_key: str = "") -> str:
    """Stable cluster key so repeated attempts on the same topic share starvation counts."""
    explicit = str(topic_key or "").strip()
    if explicit:
        return explicit[:64]
    normalized = _TOPIC_NORM_RE.sub("", str(text or "").casefold())[:48]
    if normalized:
        return "topic:" + digest([str(reason or ""), normalized])[:20]
    return "topic:" + digest([str(reason or ""), str(sender or "")])[:20]


def score(reason: str, text: str) -> int:
    """How cheap this topic is to close, from the admission evidence alone."""
    value = 0
    if reason in ADDRESSED:
        value += 3
    cleaned = (text or "").strip()
    if cleaned.endswith(("?", "？")):
        value += 2
    length = len(cleaned)
    if 0 < length <= 30:
        value += 2
    elif length <= 60:
        value += 1
    elif length > 120:
        value -= 2
    if cleaned.count("\n") > 3:
        value -= 1
    return value


def _parse(value):
    try:
        parsed = datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None else None


def empty_state():
    return {"topics": {}, "skip_counts": {}, "replies": [], "answered": []}


def _finished(topics, skip_counts, replies, answered, at, reason, sender):
    history = [item for item in answered
               if isinstance(item, dict) and _parse(item.get("at")) is not None]
    history.append({"at": at.isoformat(), "reason": reason, "sender": sender})
    return {"topics": topics,
            "skip_counts": skip_counts,
            "replies": [when.isoformat() for when in replies],
            "answered": history[-8:]}


def _record_skip(skip_counts: dict, cluster_key: str, *, at: datetime, count: int) -> dict:
    updated = dict(skip_counts)
    existing = updated.get(cluster_key)
    created = existing.get("created") if isinstance(existing, dict) and existing.get("created") else at.isoformat()
    updated[cluster_key] = {"created": created, "last_at": at.isoformat(), "skipped": count}
    if len(updated) > MAX_SKIP_TRACKED:
        ordered = sorted(updated.items(), key=lambda pair: str(pair[1].get("last_at") or pair[1].get("created") or ""))
        for stale, _ in ordered[:len(updated) - MAX_SKIP_TRACKED]:
            updated.pop(stale, None)
    return updated


def evaluate(state, *, event_id, reason, text, at, enabled, window_seconds, max_replies,
             ttl_seconds=TTL_SECONDS, max_pending=MAX_PENDING, max_skip=3, sender="",
             topic_key=""):
    """Return ``(allowed, new_state, detail)`` for one candidate event.

    One-shot rejected messages are never left in the active competing ``topics``
    pool (preventing 90s ghost-topic mute deadlocks after transient budget spikes);
    instead, per-topic cluster skip counts are tracked separately so repeated
    skips on the same topic genuinely trigger the ``starvation`` fairness escape.
    """
    if not enabled or not isinstance(at, datetime) or at.tzinfo is None:
        return True, state, {"gate": "disabled"}
    topics = {key: dict(value) for key, value in (state.get("topics") or {}).items()
              if isinstance(value, dict)}
    skip_counts = {key: dict(value) for key, value in (state.get("skip_counts") or {}).items()
                   if isinstance(value, dict)}
    replies = [when for when in (_parse(value) for value in (state.get("replies") or []))
               if when is not None and (at - when).total_seconds() <= window_seconds]
    answered = [item for item in (state.get("answered") or [])
                if isinstance(item, dict) and _parse(item.get("at")) is not None]
    ttl = max(1, int(ttl_seconds))
    for key in list(topics):
        created = _parse(topics[key].get("created"))
        if created is None or (at - created).total_seconds() > ttl:
            topics.pop(key, None)
    for key in list(skip_counts):
        anchor = _parse(skip_counts[key].get("last_at")) or _parse(skip_counts[key].get("created"))
        if anchor is None or (at - anchor).total_seconds() > ttl:
            skip_counts.pop(key, None)

    cluster_key = topic_cluster_key(reason, text, sender=sender or "", topic_key=topic_key)
    # Honor explicitly pre-queued topics keyed by event_id when present.
    queued_key = event_id if (event_id and event_id in topics) else (cluster_key if cluster_key in topics else None)
    prior_queued = topics.get(queued_key) if queued_key is not None else None
    prior_skip_entry = skip_counts.get(cluster_key) or (skip_counts.get(event_id) if event_id else None)
    prior_skipped = max(
        int(prior_queued.get("skipped", 0)) if isinstance(prior_queued, dict) else 0,
        int(prior_skip_entry.get("skipped", 0)) if isinstance(prior_skip_entry, dict) else 0,
    )

    penalty = 0
    if sender:
        for item in answered:
            when = _parse(item.get("at"))
            if (when is not None and item.get("sender") == sender
                    and item.get("reason") == reason
                    and (at - when).total_seconds() <= FEEDBACK_SECONDS):
                penalty = -2
                break
    current_score = score(reason, text) + penalty
    others = [value for key_, value in topics.items() if key_ != queued_key]
    pending = len(others) + 1
    recent = len(replies)
    detail = {"gate": "pressure", "score": current_score, "pending": pending,
              "replies": recent, "window_seconds": window_seconds,
              "max_replies": max_replies, "feedback": penalty,
              "skipped": prior_skipped, "topic_key": cluster_key}

    def _reject(decision_name: str):
        # Never keep a rejected one-shot message occupying the active competing pool.
        if queued_key is not None:
            topics.pop(queued_key, None)
        next_skipped = prior_skipped + 1
        detail["decision"] = decision_name
        detail["skipped"] = next_skipped
        updated_skips = _record_skip(skip_counts, cluster_key, at=at, count=next_skipped)
        return False, {"topics": topics, "skip_counts": updated_skips,
                       "replies": [when.isoformat() for when in replies],
                       "answered": answered[-8:]}, detail

    if recent >= max(1, int(max_replies)):
        return _reject("budget")
    if prior_skipped >= max(1, int(max_skip)):
        # 公平性兜底：同一主题连续被跳过达到上限后在预算内强制回答一次。
        detail["decision"] = "starvation"
        if queued_key is not None:
            topics.pop(queued_key, None)
        skip_counts.pop(cluster_key, None)
        if event_id:
            skip_counts.pop(event_id, None)
        replies.append(at)
        return True, _finished(topics, skip_counts, replies, answered, at, reason, sender), detail
    best_other = max((int(value.get("score", 0)) for value in others), default=None)
    detail["best_pending"] = best_other
    if pending > max_pending and current_score < 4:
        return _reject("backlog")
    if pending >= 2 and current_score <= 0:
        return _reject("hard_topic")
    if best_other is not None and best_other > current_score + 1:
        # 存在显式排队中的更易收尾话题：跳过当前消息，但不把已拒消息留在活跃池中锁死后续消息。
        return _reject("easy_first")
    if queued_key is not None:
        topics.pop(queued_key, None)
    skip_counts.pop(cluster_key, None)
    if event_id:
        skip_counts.pop(event_id, None)
    replies.append(at)
    detail["decision"] = "answer"
    return True, _finished(topics, skip_counts, replies, answered, at, reason, sender), detail


def _key(context) -> str:
    return PREFIX + digest(context.scope.key)


def decide(runtime, context, *, event_id, reason, text, at, enabled, window_seconds,
           max_replies, ttl_seconds=TTL_SECONDS):
    """Persist the gate state for one group and return ``(allowed, detail)``."""
    if not enabled:
        return True, {"gate": "disabled"}
    sender = getattr(getattr(context.actor, "principal", None), "native_account_id", "")
    with runtime.transaction() as connection:
        row = connection.execute("SELECT value FROM runtime_metadata WHERE key = ?",
                                 (_key(context),)).fetchone()
        state = json.loads(row["value"]) if row else empty_state()
        allowed, state, detail = evaluate(
            state, event_id=event_id, reason=reason, text=text, at=at, enabled=True,
            window_seconds=window_seconds, max_replies=max_replies,
            ttl_seconds=ttl_seconds, sender=sender or "")
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_key(context), json.dumps(state, ensure_ascii=False)))
    return allowed, detail
