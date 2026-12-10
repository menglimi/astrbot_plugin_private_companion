"""Actual private-message timing for interpreting queued conversational follow-ups."""

from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
import hashlib
import logging
import re

from companion_v2.execution.models import require, stamp
from companion_v2.foundation.refs import ScopeKind

from .context_budgets import (
    HARD_CAP_PRIVATE_REPLY_AFTER_CHARS,
    HARD_CAP_PRIVATE_REPLY_AFTER_TURNS,
    HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS,
    HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS,
    clamp_budget,
)
from .native_history import dialogue
from .turn_dedup import INTRA_TURN_DUPLICATE_MIN_CHARS, collapse_turn_assistant_items


logger = logging.getLogger(__name__)

INSTRUCTION = (
    "以下私聊时间线按消息先后顺序整理了刚发生过的来回（包含刚刚发出的回复与主动消息），仅作语境参考，不代表对方已读。"
    "理解对方发来的简短应声、确认或补充时，优先承接对方开口之前你刚发出的那几句；同一次发出的多条连续气泡按同一回合理解。"
    "若本轮合并了对方连发的多条消息，按各自到达先后自然串联回应；在对方开口之后才陆续发出去的句子，不要把对方更早的应声误解成对后来内容的答复。"
    "若对话记录里省略了已出现在主历史或本轮原文中的重复文本，只是为了精简，并非没发出去；未列出的近期主动消息或提醒也可结合背景自然衔接。"
    "对方连续的应声或补充通常仍在接着同一件事说，顺着原话题和进度往下接即可；若对方明确换题、纠正、否定或另指某句，就按最新意思走。"
    "标有 repeat_suppressed 的条目表示与你先前回复高度重复已自动略去，请直接推进当前话题，不要再重复刚才说过的大段话。"
)
BEFORE_TURNS = HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS
AFTER_TURNS = HARD_CAP_PRIVATE_REPLY_AFTER_TURNS
BEFORE_CHARS = HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS
AFTER_CHARS = HARD_CAP_PRIVATE_REPLY_AFTER_CHARS
# SegmentationPolicy accepts at most 64 bubbles in one reply turn.
MAX_BUBBLES_PER_TURN = 64
# Read-side repetition guard thresholds (sources are never mutated or deduplicated).
REPEAT_SUPPRESS_MIN_CHARS = 24
REPEAT_SUPPRESS_SIMILARITY = 0.85
# Conservative 64-bit SimHash Hamming threshold for >= 0.85 near-duplicates (0% false negatives).
_SIMHASH_MAX_HAMMING = 24
_LOGICAL_TURN_INITIAL_MULTIPLIER = 4
_LOGICAL_TURN_MIN_PAGE = 32
_WHITESPACE_RE = re.compile(r"\s+")
_TRAILING_PUNCT_CHARS = "。！？!?…~～、，,.;；:： "


def _simhash64(text: str) -> int:
    """Compute a fast 64-bit character-shingle SimHash in O(len(text))."""
    if not text:
        return 0
    weights = [0] * 64
    step = 2 if len(text) >= 2 else 1
    end = max(1, len(text) - step + 1)
    for idx in range(end):
        shingle = text[idx: idx + step]
        h = int.from_bytes(hashlib.blake2b(shingle.encode("utf-8"), digest_size=8).digest(), "little")
        for bit in range(64):
            if (h >> bit) & 1:
                weights[bit] += 1
            else:
                weights[bit] -= 1
    result = 0
    for bit, weight in enumerate(weights):
        if weight > 0:
            result |= 1 << bit
    return result


def _normalize_repeat_text(text):
    if not isinstance(text, str):
        return ""
    return _WHITESPACE_RE.sub("", text).strip(_TRAILING_PUNCT_CHARS)


def _is_substantial_repeat(first, second, *, first_hash: int | None = None, second_hash: int | None = None):
    if len(first) < REPEAT_SUPPRESS_MIN_CHARS or len(second) < REPEAT_SUPPRESS_MIN_CHARS:
        return False
    if first == second:
        return True
    shorter, longer = (len(first), len(second)) if len(first) <= len(second) else (len(second), len(first))
    if shorter / longer < REPEAT_SUPPRESS_SIMILARITY:
        return False
    if first_hash is not None and second_hash is not None:
        if (first_hash ^ second_hash).bit_count() > _SIMHASH_MAX_HAMMING:
            return False
    return SequenceMatcher(None, first, second).ratio() >= REPEAT_SUPPRESS_SIMILARITY


def _slice_recent_turns(entries, limit):
    """Keep the most recent ``limit`` logical turns rather than raw bubble rows."""
    if limit <= 0 or not entries:
        return []
    kept = []
    turns_seen = 0
    last_turn_key = None
    for index in range(len(entries) - 1, -1, -1):
        entry = entries[index]
        turn_id = entry.get("turn_id")
        turn_key = (entry.get("speaker"), turn_id) if turn_id else ("row", index)
        if turn_key != last_turn_key:
            if turns_seen >= limit:
                break
            turns_seen += 1
            last_turn_key = turn_key
        kept.append(entry)
    kept.reverse()
    return kept


def _suppress_repeated_assistant_turns(entries):
    """Suppress repeated substantial assistant turns on read without mutating sources.

    Keeps the first occurrence verbatim and marks later near-duplicate turns with
    ``repeat_suppressed=True`` while preserving their real ``at``, ``speaker``,
    and ``turn_id`` so timeline anchors stay intact and positive-feedback loops
    are broken.
    """
    seen: list[tuple[str, int]] = []
    suppressed = 0
    for entry in entries:
        if entry.get("speaker") != "assistant" or "sent_ref" in entry:
            continue
        text = entry.get("text")
        normalized = _normalize_repeat_text(text)
        if len(normalized) < REPEAT_SUPPRESS_MIN_CHARS:
            continue
        cur_hash = _simhash64(normalized)
        if any(_is_substantial_repeat(prev_text, normalized, first_hash=prev_hash, second_hash=cur_hash)
               for prev_text, prev_hash in seen):
            entry.pop("text", None)
            entry["repeat_suppressed"] = True
            suppressed += 1
        else:
            seen.append((normalized, cur_hash))
    return suppressed


def _distinct_logical_turn_count(items) -> int:
    seen = 0
    last_key = None
    for idx, item in enumerate(items):
        turn_id = item.get("turn_id") if isinstance(item, dict) else None
        speaker = item.get("speaker") if isinstance(item, dict) else None
        key = (speaker, turn_id) if turn_id else ("row", idx)
        if key != last_key:
            seen += 1
            last_key = key
    return seen


def _fetch_logical_turn_window(messages, context, now, *, start=None, end=None, turn_limit: int, max_chars: int):
    """Fetch dialogue via an adaptive logical-turn window instead of overfetching ``turn_limit * 64`` rows."""
    if turn_limit <= 0:
        return ()
    hard_cap = turn_limit * MAX_BUBBLES_PER_TURN
    initial_limit = min(hard_cap, max(turn_limit * _LOGICAL_TURN_INITIAL_MULTIPLIER, _LOGICAL_TURN_MIN_PAGE))
    first_page = tuple(dialogue(
        messages, context, now, start=start, end=end,
        limit=initial_limit, max_chars=max_chars, include_turns=True,
    ))
    if len(first_page) < initial_limit or _distinct_logical_turn_count(first_page) >= turn_limit:
        return first_page
    if initial_limit >= hard_cap:
        return first_page
    # Only widen when a multi-bubble burst actually filled the initial page without reaching turn_limit.
    widened_limit = min(hard_cap, initial_limit * 4)
    return tuple(dialogue(
        messages, context, now, start=start, end=end,
        limit=widened_limit, max_chars=max_chars, include_turns=True,
    ))


def _moment(value):
    try:
        at = datetime.fromisoformat(value) if isinstance(value, str) else value
        return at if isinstance(at, datetime) and at.tzinfo is not None else None
    except ValueError:
        return None


def merged_input_sequence(entries):
    """Keep each merged plain input's own arrival time without changing its identity."""
    result = []
    for entry in entries:
        if len(entry) >= 3:
            event, text, value = entry[:3]
        else:
            event, text = entry
            value = getattr(event, "created_at", None)
        try:
            at = datetime.fromtimestamp(value, timezone.utc) if type(value) in (int, float) else _moment(value)
        except (ValueError, OverflowError, OSError):
            at = None
        if at is not None and isinstance(text, str) and text.strip():
            result.append({"text": text, "received_at": stamp(at)})
    return sorted(result, key=lambda item: item["received_at"])


def capture_private_reply_context(messages, context, native_input, *, at, merged_inputs=(),
                                  confirmed_contacts=(), before_turns=BEFORE_TURNS,
                                  after_turns=AFTER_TURNS, before_chars=BEFORE_CHARS,
                                  after_chars=AFTER_CHARS):
    """Merge authorized delivery material with input observations and native send callbacks."""
    if getattr(getattr(context, "scope", None), "kind", None) is not ScopeKind.PRIVATE:
        return None
    before_chars = clamp_budget(before_chars, hard_cap=BEFORE_CHARS, default=BEFORE_CHARS)
    after_chars = clamp_budget(after_chars, hard_cap=AFTER_CHARS, default=AFTER_CHARS)
    before_limit = clamp_budget(before_turns, hard_cap=BEFORE_TURNS, default=BEFORE_TURNS) if before_chars else 0
    after_limit = clamp_budget(after_turns, hard_cap=AFTER_TURNS, default=AFTER_TURNS) if after_chars else 0
    if before_limit == 0 and after_limit == 0:
        return None
    received = _moment(getattr(native_input, "at", None))
    now = _moment(at)
    if received is None or now is None or received > now:
        return None
    require(messages.tasks.authorize_context(context, action="conversation.reply", observed_at=now))
    inputs = [{"text": native_input.text, "received_at": stamp(received)}]
    if merged_inputs:
        inputs = [{"text": item["text"], "received_at": stamp(moment)}
                  for item in merged_inputs
                  if isinstance(item, dict) and isinstance(item.get("text"), str)
                  and (moment := _moment(item.get("received_at"))) is not None
                  and moment <= now]
        inputs.sort(key=lambda item: item["received_at"])
        if not inputs:
            inputs = [{"text": native_input.text, "received_at": stamp(received)}]
        else:
            received = _moment(inputs[0]["received_at"])
    earlier = (_fetch_logical_turn_window(messages, context, now, end=stamp(received),
                                          turn_limit=before_limit, max_chars=before_chars)
               if before_limit > 0 else ())
    later = (_fetch_logical_turn_window(messages, context, now, start=stamp(received), end=stamp(now),
                                        turn_limit=after_limit, max_chars=after_chars)
             if after_limit > 0 else ())

    sent_before, sent_after = [], []
    for contact in confirmed_contacts:
        sent_at = _moment(contact["delivered_at"])
        raw_text = contact.get("text") if isinstance(contact.get("text"), str) else ""
        image_count = contact.get("image_count")
        has_image = type(image_count) is int and image_count > 0
        rendered_text = raw_text.strip()
        if has_image:
            marker = "[图片]" if image_count == 1 else f"[{image_count}张图片]"
            if not rendered_text:
                rendered_text = marker
            elif marker not in rendered_text:
                rendered_text = f"{rendered_text}\n{marker}"
        if sent_at is None or sent_at > now or not rendered_text:
            continue
        ref = contact["ref"]
        entry = {"speaker": "assistant", "text": rendered_text, "at": stamp(sent_at),
                 "turn_id": "contact:" + ref, "sent_ref": ref, "part": contact["part"]}
        if has_image:
            entry["image_count"] = image_count
        same_truncated_second = (
            received.microsecond == 0
            and sent_at > received
            and (sent_at - received) < timedelta(seconds=1)
        )
        (sent_before if sent_at <= received or same_truncated_second else sent_after).append(entry)
    if sent_before:
        earlier = sorted((*earlier, *sent_before), key=lambda item: item["at"])
    if sent_after:
        later = sorted((*later, *sent_after), key=lambda item: item["at"])

    def project(items, *, after_input=False, limit):
        result = []
        turn_bubbles = []
        previous_speaker = None
        for item in items:
            if item["speaker"] == "user" and item["event_id"] == native_input.event_id:
                previous_speaker = None
                continue
            moment = _moment(item["at"])
            is_after = moment is not None and moment > received and not (
                "sent_ref" in item
                and received.microsecond == 0
                and (moment - received) < timedelta(seconds=1)
            )
            if moment is None or is_after != after_input:
                previous_speaker = None
                continue
            if after_input and item["speaker"] != "assistant":
                previous_speaker = None
                continue
            entry = {name: item[name] for name in ("speaker", "text", "at", "turn_id")}
            if "sent_ref" in item:
                entry.update(sent_ref=item["sent_ref"], part=item["part"])
                if "image_count" in item:
                    entry["image_count"] = item["image_count"]
                result.append(entry)
                turn_bubbles.append(None)
            elif (entry["speaker"] == previous_speaker == "assistant" and entry["turn_id"]
                    and result[-1]["turn_id"] == entry["turn_id"]):
                bubbles = turn_bubbles[-1]
                bubbles.append(entry["text"])
                collapsed = collapse_turn_assistant_items(
                    bubbles,
                    text_of=lambda text: text,
                    min_exact_chars=INTRA_TURN_DUPLICATE_MIN_CHARS,
                )
                result[-1]["text"] = "\n".join(collapsed)
                result[-1]["at"] = entry["at"]
            else:
                result.append(entry)
                turn_bubbles.append([entry["text"]])
            previous_speaker = entry["speaker"]
        return _slice_recent_turns(result, limit)

    before = project(earlier, limit=before_limit)
    after = project(later, after_input=True, limit=after_limit)
    suppressed_turns = _suppress_repeated_assistant_turns(before)
    if suppressed_turns:
        logger.warning(
            "[CompanionV2] private_reply_context suppressed repeated assistant turns count=%d",
            suppressed_turns,
        )
    last_reply = next((item["turn_id"] for item in reversed(before)
                       if item["speaker"] == "assistant"), None)
    payload = {"input_received_at": stamp(received), "captured_at": stamp(now),
               "current_inputs": inputs, "before_input": before, "after_input": after,
               "last_sent_reply_turn_id": last_reply, "history_is_bounded": True,
               "delivery_evidence": ("native_send_return; confirmed_contact_receipt; recipient_read_unknown"
                                     if sent_before or sent_after else "native_send_return; recipient_read_unknown")}
    if suppressed_turns:
        payload["repeat_suppression"] = {"detected": True, "suppressed_turns": suppressed_turns}
    return payload
