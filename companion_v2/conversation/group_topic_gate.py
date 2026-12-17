"""Pressure-aware topic admission for group replies.

High-pressure groups do not queue one question; several topics arrive while the
role is still answering the previous one.  This gate keeps a bounded topic
backlog per group, spends a reply only on topics that are cheap to close, and
lets the rest expire silently — the unanswered backlog is the debounce.

It is opt-in through the existing high-intensity closeout switch so ordinary
groups keep their current reply rate.  Selection is heuristic, no extra model
call: explicit addresses, short/clear questions score high; long or ambiguous
questions score low.  Admission (``admit``) and budget consumption
(``commit_reply``) are strictly separated so a model choosing ``<pc_skip/>``
never wastes reply budget.  Normal back-and-forth with a recently answered
speaker gets a ``+1`` continuity bonus, while only ``>=3`` consecutive
unanswered spam messages from the same speaker incur a mild ``-2`` merge
penalty.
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
SPAM_BURST_THRESHOLD = 3
SHORT_TEXT_CLUSTER_THRESHOLD = 8
ADDRESSED = frozenset((
    "mention", "native_wakeup", "quoted_reply", "native_quote", "direct_word",
    "active_follow_up", "reply_follow_up",
))
_TOPIC_NORM_RE = re.compile(r"[^\w\u4e00-\u9fff]+", re.UNICODE)


def topic_cluster_key(
    reason: str,
    text: str,
    *,
    sender: str = "",
    topic_key: str = "",
    reply_to_id: str = "",
) -> str:
    """Stable cluster key so repeated attempts on the same topic share starvation counts.

    Short utterances (< 8 normalized chars) and quoted replies include
    ``sender`` / ``reply_to_id`` so unrelated brief replies ("嗯", "真的吗") or
    quotes targeting different messages never collapse into one cluster.
    """
    explicit = str(topic_key or "").strip()
    if explicit:
        return explicit[:64]
    normalized = _TOPIC_NORM_RE.sub("", str(text or "").casefold())[:48]
    sender_ref = str(sender or "").strip()[:64]
    reply_ref = str(reply_to_id or "").strip()[:64]
    if reply_ref:
        return "topic:" + digest([str(reason or ""), normalized, sender_ref, "reply:" + reply_ref])[:20]
    if not normalized or len(normalized) < SHORT_TEXT_CLUSTER_THRESHOLD:
        return "topic:" + digest([str(reason or ""), normalized, sender_ref])[:20]
    return "topic:" + digest([str(reason or ""), normalized])[:20]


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
    return {
        "topics": {},
        "skip_counts": {},
        "replies": [],
        "answered": [],
        "sender_bursts": {},
    }


def _prune_sender_bursts(raw_bursts, *, at: datetime, feedback_seconds: int = FEEDBACK_SECONDS) -> dict:
    bursts = {}
    if not isinstance(raw_bursts, dict):
        return bursts
    for key, entry in raw_bursts.items():
        if not isinstance(key, str) or not key or not isinstance(entry, dict):
            continue
        last_at = _parse(entry.get("last_at"))
        count = entry.get("count", 0)
        if last_at is None or type(count) is not int or count <= 0:
            continue
        if 0 <= (at - last_at).total_seconds() <= feedback_seconds:
            bursts[key] = {"count": count, "last_at": last_at.isoformat()}
    if len(bursts) > MAX_SKIP_TRACKED:
        ordered = sorted(bursts.items(), key=lambda pair: str(pair[1].get("last_at") or ""))
        for stale, _ in ordered[:len(bursts) - MAX_SKIP_TRACKED]:
            bursts.pop(stale, None)
    return bursts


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


def commit_reply_state(
    state: dict | None,
    *,
    at: datetime,
    reason: str = "",
    sender: str = "",
    window_seconds: int | None = None,
    event_id: str = "",
    topic_key: str = "",
) -> dict:
    """Commit one actually delivered non-``<pc_skip/>`` reply into gate state.

    Spends reply budget (``replies``), records ``answered`` for continuity
    scoring, and resets the answered speaker's consecutive unanswered burst.
    """
    base = dict(state or empty_state())
    if not isinstance(at, datetime) or at.tzinfo is None:
        return base
    effective_window = (
        max(1, int(window_seconds))
        if window_seconds is not None
        else max(1, int(base.get("window_seconds") or TTL_SECONDS))
    )
    topics = {
        key: dict(value)
        for key, value in (base.get("topics") or {}).items()
        if isinstance(value, dict)
    }
    skip_counts = {
        key: dict(value)
        for key, value in (base.get("skip_counts") or {}).items()
        if isinstance(value, dict)
    }
    if event_id:
        topics.pop(event_id, None)
        skip_counts.pop(event_id, None)
    if topic_key:
        topics.pop(topic_key, None)
        skip_counts.pop(topic_key, None)
    replies = [
        when
        for when in (_parse(value) for value in (base.get("replies") or []))
        if when is not None and (at - when).total_seconds() <= effective_window
    ]
    replies.append(at)
    answered = [
        item
        for item in (base.get("answered") or [])
        if isinstance(item, dict) and _parse(item.get("at")) is not None
    ]
    answered.append({"at": at.isoformat(), "reason": str(reason or ""), "sender": str(sender or "")})
    bursts = _prune_sender_bursts(base.get("sender_bursts"), at=at)
    if sender:
        bursts.pop(str(sender), None)
    return {
        "topics": topics,
        "skip_counts": skip_counts,
        "replies": [when.isoformat() for when in replies],
        "answered": answered[-8:],
        "sender_bursts": bursts,
        "window_seconds": effective_window,
    }


def admit(
    state,
    *,
    event_id,
    reason,
    text,
    at,
    enabled,
    window_seconds,
    max_replies,
    ttl_seconds=TTL_SECONDS,
    max_pending=MAX_PENDING,
    max_skip=3,
    sender="",
    topic_key="",
    reply_to_id="",
):
    """Evaluate admission ONLY without spending reply budget.

    Call ``commit_reply_state`` / ``commit_reply`` once a non-``<pc_skip/>``
    reply is actually delivered so skipped turns never consume group budget.
    """
    if not enabled or not isinstance(at, datetime) or at.tzinfo is None:
        return True, state, {"gate": "disabled"}
    topics = {
        key: dict(value)
        for key, value in (state.get("topics") or {}).items()
        if isinstance(value, dict)
    }
    skip_counts = {
        key: dict(value)
        for key, value in (state.get("skip_counts") or {}).items()
        if isinstance(value, dict)
    }
    replies = [
        when
        for when in (_parse(value) for value in (state.get("replies") or []))
        if when is not None and (at - when).total_seconds() <= window_seconds
    ]
    answered = [
        item
        for item in (state.get("answered") or [])
        if isinstance(item, dict) and _parse(item.get("at")) is not None
    ]
    bursts = _prune_sender_bursts(state.get("sender_bursts"), at=at)
    ttl = max(1, int(ttl_seconds))
    for key in list(topics):
        created = _parse(topics[key].get("created"))
        if created is None or (at - created).total_seconds() > ttl:
            topics.pop(key, None)
    for key in list(skip_counts):
        anchor = _parse(skip_counts[key].get("last_at")) or _parse(skip_counts[key].get("created"))
        if anchor is None or (at - anchor).total_seconds() > ttl:
            skip_counts.pop(key, None)

    cluster_key = topic_cluster_key(
        reason,
        text,
        sender=sender or "",
        topic_key=topic_key,
        reply_to_id=reply_to_id or "",
    )
    # Honor explicitly pre-queued topics keyed by event_id when present.
    queued_key = event_id if (event_id and event_id in topics) else (cluster_key if cluster_key in topics else None)
    prior_queued = topics.get(queued_key) if queued_key is not None else None
    prior_skip_entry = skip_counts.get(cluster_key) or (skip_counts.get(event_id) if event_id else None)
    prior_skipped = max(
        int(prior_queued.get("skipped", 0)) if isinstance(prior_queued, dict) else 0,
        int(prior_skip_entry.get("skipped", 0)) if isinstance(prior_skip_entry, dict) else 0,
    )

    feedback = 0
    unanswered_streak = 0
    if sender:
        prev_burst = bursts.get(sender)
        prev_count = int(prev_burst.get("count", 0)) if isinstance(prev_burst, dict) else 0
        unanswered_streak = prev_count + 1
        bursts[sender] = {"count": unanswered_streak, "last_at": at.isoformat()}
        if unanswered_streak >= SPAM_BURST_THRESHOLD:
            # Only >=3 consecutive unanswered messages from the same speaker incur
            # a mild merge/deprioritization penalty.
            feedback = -2
        else:
            for item in reversed(answered):
                when = _parse(item.get("at"))
                if (
                    when is not None
                    and item.get("sender") == sender
                    and 0 <= (at - when).total_seconds() <= FEEDBACK_SECONDS
                ):
                    # Normal back-and-forth continuity within 45s gets +1 instead of -2.
                    feedback = 1
                    break

    current_score = score(reason, text) + feedback
    others = [value for key_, value in topics.items() if key_ != queued_key]
    pending = len(others) + 1
    recent = len(replies)
    detail = {
        "gate": "pressure",
        "score": current_score,
        "pending": pending,
        "replies": recent,
        "window_seconds": window_seconds,
        "max_replies": max_replies,
        "feedback": feedback,
        "unanswered_streak": unanswered_streak,
        "skipped": prior_skipped,
        "topic_key": cluster_key,
    }

    def _state_doc(updated_skips: dict):
        return {
            "topics": topics,
            "skip_counts": updated_skips,
            "replies": [when.isoformat() for when in replies],
            "answered": answered[-8:],
            "sender_bursts": bursts,
            "window_seconds": max(1, int(window_seconds)),
        }

    def _reject(decision_name: str):
        # Never keep a rejected one-shot message occupying the active competing pool.
        if queued_key is not None:
            topics.pop(queued_key, None)
        next_skipped = prior_skipped + 1
        detail["decision"] = decision_name
        detail["skipped"] = next_skipped
        updated_skips = _record_skip(skip_counts, cluster_key, at=at, count=next_skipped)
        return False, _state_doc(updated_skips), detail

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
        return True, _state_doc(skip_counts), detail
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
    detail["decision"] = "answer"
    return True, _state_doc(skip_counts), detail


def evaluate(
    state,
    *,
    event_id,
    reason,
    text,
    at,
    enabled,
    window_seconds,
    max_replies,
    ttl_seconds=TTL_SECONDS,
    max_pending=MAX_PENDING,
    max_skip=3,
    sender="",
    topic_key="",
    reply_to_id="",
    commit=False,
):
    """Evaluate admission and optionally commit budget (defaults to ``commit=False``)."""
    allowed, next_state, detail = admit(
        state,
        event_id=event_id,
        reason=reason,
        text=text,
        at=at,
        enabled=enabled,
        window_seconds=window_seconds,
        max_replies=max_replies,
        ttl_seconds=ttl_seconds,
        max_pending=max_pending,
        max_skip=max_skip,
        sender=sender,
        topic_key=topic_key,
        reply_to_id=reply_to_id,
    )
    if allowed and commit and enabled and isinstance(at, datetime) and at.tzinfo is not None:
        next_state = commit_reply_state(
            next_state,
            at=at,
            reason=reason,
            sender=sender or "",
            window_seconds=window_seconds,
            event_id=event_id or "",
            topic_key=detail.get("topic_key", ""),
        )
    return allowed, next_state, detail


def _key(context) -> str:
    return PREFIX + digest(context.scope.key)


def decide(
    runtime,
    context,
    *,
    event_id,
    reason,
    text,
    at,
    enabled,
    window_seconds,
    max_replies,
    ttl_seconds=TTL_SECONDS,
    reply_to_id="",
    commit=False,
):
    """Persist admission check for one group without pre-spending reply budget."""
    if not enabled:
        return True, {"gate": "disabled"}
    sender = getattr(getattr(context.actor, "principal", None), "native_account_id", "")
    with runtime.transaction() as connection:
        row = connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (_key(context),),
        ).fetchone()
        state = json.loads(row["value"]) if row else empty_state()
        allowed, state, detail = evaluate(
            state,
            event_id=event_id,
            reason=reason,
            text=text,
            at=at,
            enabled=True,
            window_seconds=window_seconds,
            max_replies=max_replies,
            ttl_seconds=ttl_seconds,
            sender=sender or "",
            reply_to_id=reply_to_id or "",
            commit=commit,
        )
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (_key(context), json.dumps(state, ensure_ascii=False)),
        )
    return allowed, detail


def commit_reply(
    runtime,
    context,
    *,
    at,
    reason: str = "",
    sender: str = "",
    window_seconds: int | None = None,
    event_id: str = "",
    topic_key: str = "",
    only_if_initialized: bool = False,
) -> bool:
    """Persist an actually delivered reply into the group's topic-gate ledger."""
    if not isinstance(at, datetime) or at.tzinfo is None:
        return False
    resolved_sender = sender or getattr(getattr(context.actor, "principal", None), "native_account_id", "") or ""
    key = _key(context)
    with runtime.transaction() as connection:
        row = connection.execute(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None and only_if_initialized:
            return False
        state = json.loads(row["value"]) if row else empty_state()
        updated = commit_reply_state(
            state,
            at=at,
            reason=reason,
            sender=resolved_sender,
            window_seconds=window_seconds,
            event_id=event_id,
            topic_key=topic_key,
        )
        connection.execute(
            "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, json.dumps(updated, ensure_ascii=False)),
        )
    return True
