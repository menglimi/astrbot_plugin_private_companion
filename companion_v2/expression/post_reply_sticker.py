"""Zero-extra-LLM-round (<15ms) post-reply sticker matcher & social rhythm engine.

Clean-room pure domain module (zero host / AstrBot imports, zero hardcoded NLP
wordlists, zero NSFW censorship, zero permanent DB writes for borrowed context
stickers). Reuses the dual-space vector cosine similarity and temperature
Softmax anti-repeat math from ``companion_v2.expression.reactions``.

Upgrades:
1. Fast guards: opt-out preference (``sticker_pref_signal == "opt_out"``),
   inappropriate turn posture (``serious | distressed | hostile``), or reply
   already carrying an image/sticker -> immediate skip.
2. Cooldown adaptive margin widening: normally retains candidates within
   ``0.10`` of Top-1 above ``min_score``; when Top-1 is cooling down and no
   other fresh sticker sits inside ``0.10``, automatically widens tolerance to
   ``0.18`` (bounded by a minimum emotion floor) instead of giving up or
   repeating Top-1.
3. Natural placement orchestration (``after_text`` | ``natural_mixed``):
   short high-emotion replies can naturally emit ``before_text`` ("先甩表情再
   吐槽") or low-probability ``standalone`` ("直接单甩表情包") while strictly
   protecting questions, digits, URLs, code snippets, and multi-bubble turns.
4. In-memory group context sticker borrow ("偷图接梗"): bounded per-scope
   ring buffer (8 items, 10-minute TTL, zero DB persistence) with low-frequency
   anti-spam cooldown and zero extra LLM/VLM calls.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import math
import random
import re
import threading
import time
from typing import Any

from companion_v2.expression.reactions import (
    COOLDOWN_SECONDS_SCALE,
    COOLDOWN_TURNS_SCALE,
    DUAL_SPACE_CONTENT_WEIGHT,
    DUAL_SPACE_EMOTION_WEIGHT,
    SOFTMAX_MARGIN,
    SOFTMAX_TEMPERATURE,
    SOFTMAX_WIDENED_MARGIN,
    dual_cooldown_recovery,
    dual_space_similarity,
    score_candidates_dual_space,
)


DEFAULT_POST_REPLY_STICKER_MIN_SCORE = 0.74
DEFAULT_POST_REPLY_STICKER_PROBABILITY = 0.38
DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW = 3
DEFAULT_POST_REPLY_STICKER_TOP_K = 10
DEFAULT_POST_REPLY_STICKER_MARGIN = SOFTMAX_MARGIN
DEFAULT_POST_REPLY_STICKER_WIDENED_MARGIN = SOFTMAX_WIDENED_MARGIN
DEFAULT_POST_REPLY_STICKER_EMOTION_FLOOR = 0.50

DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE = "after_text"
POST_REPLY_STICKER_PLACEMENT_MODES = frozenset({"after_text", "natural_mixed"})
POST_REPLY_STICKER_PLACEMENTS = frozenset({"after_text", "before_text", "standalone"})
DEFAULT_POST_REPLY_STICKER_DELAY_MIN_SECONDS = 2.0
DEFAULT_POST_REPLY_STICKER_DELAY_MAX_SECONDS = 5.5

DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED = False
DEFAULT_CONTEXT_BORROW_MAX_ITEMS = 8
DEFAULT_CONTEXT_BORROW_TTL_SECONDS = 600.0
DEFAULT_CONTEXT_BORROW_COOLDOWN_TURNS = 4
DEFAULT_CONTEXT_BORROW_COOLDOWN_SECONDS = 180.0
DEFAULT_CONTEXT_BORROW_PROBABILITY = 0.28

SUPPRESSED_TURN_POSTURES = frozenset({"serious", "distressed", "hostile"})
_PLAYFUL_POSTURES = frozenset({"playful", "casual", "warm", "excited", "teasing"})
_MAX_TRACKED_SCOPES = 256
_SUBSTANTIVE_TOKEN_RE = re.compile(r"(?:https?://|www\.|`|\d)", re.IGNORECASE)
_STRONG_EMOTION_PUNCT = frozenset(("!", "！", "~", "～", "…"))


def normalize_post_reply_sticker_placement_mode(value: Any) -> str:
    """Normalize ``post_reply_sticker_placement_mode`` with safe fallback."""
    cleaned = str(value or "").strip().lower()
    if cleaned in POST_REPLY_STICKER_PLACEMENT_MODES:
        return cleaned
    return DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE


def compute_post_reply_sticker_delay_seconds(
    *,
    seed: Any = None,
    min_seconds: float = DEFAULT_POST_REPLY_STICKER_DELAY_MIN_SECONDS,
    max_seconds: float = DEFAULT_POST_REPLY_STICKER_DELAY_MAX_SECONDS,
) -> float:
    """Deterministic human-like jitter delay (2.0-5.5s) for independent after_text sticker bubbles."""
    lo = max(0.0, float(min_seconds))
    hi = max(lo, float(max_seconds))
    if hi <= lo:
        return round(lo, 2)
    digest_bytes = hashlib.sha256(str(seed or "sticker-delay").encode("utf-8", errors="replace")).digest()
    fraction = int.from_bytes(digest_bytes[:8], "big") / float((1 << 64) - 1)
    return round(lo + (hi - lo) * fraction, 2)


@dataclass(frozen=True)
class PostReplyStickerDecision:
    """Result of evaluating whether to attach a post-reply sticker."""

    selected: bool
    item_id: str = ""
    score: float = 0.0
    elapsed_ms: float = 0.0
    reason: str = ""
    candidate: Mapping[str, Any] | None = None
    placement: str = DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE
    source: str = "catalog"
    widened_cooldown: bool = False
    delivery_mode: str = "separate_message"
    delay_seconds: float = 0.0


@dataclass(frozen=True)
class ContextBorrowedSticker:
    """Ephemeral in-memory group-member sticker eligible for short-TTL borrowing."""

    item_id: str
    observed_at: float
    sender_id: str = ""
    url: str = ""
    file_path: str = ""
    sub_type: int | None = None
    mime_type: str = ""
    summary: str = ""
    reuse_count: int = 1
    emotion_vector: tuple[float, ...] | None = None
    content_vector: tuple[float, ...] | None = None

    def to_candidate(self) -> dict[str, Any]:
        cand: dict[str, Any] = {
            "id": self.item_id,
            "url": self.url,
            "path": self.file_path,
            "mime_type": self.mime_type,
            "sender_id": self.sender_id,
            "observed_at": self.observed_at,
            "reuse_count": self.reuse_count,
            "source": "context_borrow",
        }
        if self.sub_type is not None:
            cand["sub_type"] = self.sub_type
        if self.summary:
            cand["summary"] = self.summary
        if self.emotion_vector is not None:
            cand["emotion_vector"] = self.emotion_vector
        if self.content_vector is not None:
            cand["content_vector"] = self.content_vector
        return cand


class GroupStickerBorrowBuffer:
    """Pure in-memory bounded ring buffer (8 items / 10 min TTL) for group stickers.

    Never writes to disk or permanent reaction stores; expired entries are purged
    lazily on read/write and inactive scopes are LRU-evicted.
    """

    def __init__(
        self,
        *,
        max_items: int = DEFAULT_CONTEXT_BORROW_MAX_ITEMS,
        ttl_seconds: float = DEFAULT_CONTEXT_BORROW_TTL_SECONDS,
        max_scopes: int = _MAX_TRACKED_SCOPES,
        clock=time.monotonic,
    ) -> None:
        self.max_items = max(1, int(max_items))
        self.ttl_seconds = max(1.0, float(ttl_seconds))
        self._max_scopes = max(16, int(max_scopes))
        self._clock = clock
        self._lock = threading.RLock()
        self._scopes: OrderedDict[str, deque[ContextBorrowedSticker]] = OrderedDict()

    def _prune_deque(self, buf: deque[ContextBorrowedSticker], ts: float) -> None:
        cutoff = ts - self.ttl_seconds
        while buf and buf[0].observed_at < cutoff:
            buf.popleft()

    def observe(
        self,
        scope_key: str,
        *,
        item_id: str = "",
        url: str = "",
        file_path: str = "",
        sender_id: str = "",
        sub_type: int | None = None,
        mime_type: str = "",
        summary: str = "",
        emotion_vector: Sequence[float] | None = None,
        content_vector: Sequence[float] | None = None,
        now: float | None = None,
    ) -> ContextBorrowedSticker | None:
        """Record a non-bot group member's sticker into the ephemeral ring buffer."""
        key = str(scope_key or "").strip()
        clean_url = str(url or "").strip()
        clean_path = str(file_path or "").strip()
        if not key or (not clean_url and not clean_path):
            return None
        ts = float(self._clock() if now is None else now)
        cleaned_id = str(item_id or "").strip()
        if not cleaned_id:
            fingerprint_source = clean_url or clean_path
            cleaned_id = "ctx-borrow:" + hashlib.sha256(
                fingerprint_source.encode("utf-8", errors="replace")
            ).hexdigest()[:16]
        clean_sender = str(sender_id or "").strip()
        emo_tuple = tuple(float(v) for v in emotion_vector) if emotion_vector is not None else None
        cnt_tuple = tuple(float(v) for v in content_vector) if content_vector is not None else None

        with self._lock:
            buf = self._scopes.get(key)
            if buf is None:
                buf = deque(maxlen=self.max_items)
                self._scopes[key] = buf
            else:
                self._scopes.move_to_end(key)
            while len(self._scopes) > self._max_scopes:
                self._scopes.popitem(last=False)
            self._prune_deque(buf, ts)

            reuse_count = 1
            for existing in list(buf):
                if existing.item_id == cleaned_id:
                    reuse_count = existing.reuse_count + 1
                    buf.remove(existing)
                    break

            entry = ContextBorrowedSticker(
                item_id=cleaned_id,
                observed_at=ts,
                sender_id=clean_sender,
                url=clean_url,
                file_path=clean_path,
                sub_type=sub_type,
                mime_type=str(mime_type or "").strip(),
                summary=str(summary or "").strip(),
                reuse_count=reuse_count,
                emotion_vector=emo_tuple,
                content_vector=cnt_tuple,
            )
            buf.append(entry)
            return entry

    def recent(self, scope_key: str, *, now: float | None = None) -> tuple[ContextBorrowedSticker, ...]:
        """Return unexpired borrowed stickers for ``scope_key`` (oldest to newest)."""
        key = str(scope_key or "").strip()
        if not key:
            return ()
        ts = float(self._clock() if now is None else now)
        with self._lock:
            buf = self._scopes.get(key)
            if buf is None:
                return ()
            self._prune_deque(buf, ts)
            if not buf:
                self._scopes.pop(key, None)
                return ()
            self._scopes.move_to_end(key)
            return tuple(buf)

    def clear(self, scope_key: str | None = None) -> None:
        with self._lock:
            if scope_key is None:
                self._scopes.clear()
            else:
                self._scopes.pop(str(scope_key).strip(), None)


def choose_post_reply_sticker_placement(
    *,
    placement_mode: str,
    reply_text: str,
    raw_score: float,
    emotion_score: float,
    turn_posture: str = "casual",
    source: str = "catalog",
    allow_standalone: bool = True,
    rng: random.Random | None = None,
) -> str:
    """Choose ``after_text``, ``before_text``, or low-prob ``standalone`` placement.

    Purely structural & numerical (zero NLP wordlists):
    - ``after_text`` mode always returns ``"after_text"``.
    - ``natural_mixed`` enables:
      * low-probability ``standalone`` ONLY for ultra-short (<= 8 visible chars)
        non-question, non-substantive (no digits/URL/code) high-emotion replies
        when ``allow_standalone=True``;
      * natural ``before_text`` for short (<= 22 visible chars) expressive replies;
      * ``after_text`` otherwise.
    """
    if normalize_post_reply_sticker_placement_mode(placement_mode) != "natural_mixed":
        return "after_text"
    posture = str(turn_posture or "casual").strip().lower()
    if posture in SUPPRESSED_TURN_POSTURES:
        return "after_text"

    stripped = str(reply_text or "").strip()
    visible_chars = len("".join(stripped.split()))
    if visible_chars <= 0:
        return "after_text"

    has_question = ("?" in stripped) or ("？" in stripped)
    has_substantive = bool(_SUBSTANTIVE_TOKEN_RE.search(stripped))
    has_strong_punct = any(ch in _STRONG_EMOTION_PUNCT for ch in stripped)
    high_emotion = (
        float(emotion_score) >= 0.84
        or float(raw_score) >= 0.86
        or (source == "context_borrow" and float(raw_score) >= 0.80)
    )
    active_rng = rng if rng is not None else random.Random()
    roll = active_rng.random()

    # Low-probability standalone sticker only for ultra-short high-emotion reactions.
    standalone_prob = 0.0
    if (
        allow_standalone
        and visible_chars <= 8
        and not has_question
        and not has_substantive
        and (high_emotion or source == "context_borrow")
    ):
        standalone_prob = 0.22 if (has_strong_punct or source == "context_borrow") else 0.16
        if roll < standalone_prob:
            return "standalone"

    # Natural "sticker before text" on short expressive replies.
    if visible_chars <= 22 and (high_emotion or has_strong_punct or posture in _PLAYFUL_POSTURES):
        before_prob = 0.40 if (high_emotion or has_strong_punct or source == "context_borrow") else 0.30
        if roll < standalone_prob + before_prob:
            return "before_text"

    return "after_text"


def _item_id(candidate: Mapping[str, Any]) -> str:
    for key in ("id", "item_id", "sticker_id", "hash", "asset_id"):
        val = candidate.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _deterministic_rng(seed: Any) -> random.Random:
    if seed is None:
        return random.Random()
    digest_bytes = hashlib.sha256(str(seed).encode("utf-8", errors="replace")).digest()
    return random.Random(int.from_bytes(digest_bytes[:8], "big"))


def _softmax_sample(
    scored_items: Sequence[tuple[Any, ...]],
    *,
    temperature: float = SOFTMAX_TEMPERATURE,
    rng: random.Random,
) -> tuple[Any, ...]:
    """Sample one candidate by temperature Softmax over ``adjusted_score`` (index 3)."""
    if len(scored_items) == 1:
        return scored_items[0]
    temp = max(1e-4, float(temperature))
    max_adj = max(entry[3] for entry in scored_items)
    weights: list[float] = []
    for entry in scored_items:
        z = max(-40.0, min(0.0, (entry[3] - max_adj) / temp))
        weights.append(math.exp(z))
    total = sum(weights)
    if not math.isfinite(total) or total <= 0.0:
        return scored_items[0]
    pick = rng.random() * total
    acc = 0.0
    for entry, weight in zip(scored_items, weights):
        acc += weight
        if pick <= acc:
            return entry
    return scored_items[-1]


def _normalize_borrowed_entries(
    entries: Sequence[ContextBorrowedSticker | Mapping[str, Any]],
    *,
    ts: float,
    ttl_seconds: float,
) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for raw in entries or ():
        if isinstance(raw, ContextBorrowedSticker):
            cand = raw.to_candidate()
        elif isinstance(raw, Mapping):
            cand = dict(raw)
            cand.setdefault("source", "context_borrow")
        else:
            continue
        iid = _item_id(cand)
        url = str(cand.get("url") or "").strip()
        path = str(cand.get("path") or cand.get("file_path") or "").strip()
        if not iid or (not url and not path):
            continue
        obs = cand.get("observed_at")
        if isinstance(obs, (int, float)) and not isinstance(obs, bool):
            age = ts - float(obs)
            if age > ttl_seconds:
                continue
        normalized.append(cand)
    return normalized


class PostReplyStickerMatcher:
    """Stateful per-scope <15ms post-reply sticker matcher with adaptive widening & borrow."""

    def __init__(
        self,
        *,
        min_score: float = DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
        send_probability: float = DEFAULT_POST_REPLY_STICKER_PROBABILITY,
        recent_window: int = DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW,
        temperature: float = SOFTMAX_TEMPERATURE,
        cooldown_seconds: float = COOLDOWN_SECONDS_SCALE,
        cooldown_turns: float = COOLDOWN_TURNS_SCALE,
        margin: float = DEFAULT_POST_REPLY_STICKER_MARGIN,
        widened_margin: float = DEFAULT_POST_REPLY_STICKER_WIDENED_MARGIN,
        context_borrow_cooldown_turns: int = DEFAULT_CONTEXT_BORROW_COOLDOWN_TURNS,
        context_borrow_cooldown_seconds: float = DEFAULT_CONTEXT_BORROW_COOLDOWN_SECONDS,
        context_borrow_ttl_seconds: float = DEFAULT_CONTEXT_BORROW_TTL_SECONDS,
        max_scopes: int = _MAX_TRACKED_SCOPES,
        clock=time.monotonic,
    ) -> None:
        self.min_score = float(min_score)
        self.send_probability = max(0.0, min(1.0, float(send_probability)))
        self.recent_window = max(1, int(recent_window))
        self.temperature = max(1e-4, float(temperature))
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self.cooldown_turns = max(1.0, float(cooldown_turns))
        self.margin = max(0.0, float(margin))
        self.widened_margin = max(self.margin, float(widened_margin))
        self.context_borrow_cooldown_turns = max(1, int(context_borrow_cooldown_turns))
        self.context_borrow_cooldown_seconds = max(1.0, float(context_borrow_cooldown_seconds))
        self.context_borrow_ttl_seconds = max(1.0, float(context_borrow_ttl_seconds))
        self._max_scopes = max(16, int(max_scopes))
        self._clock = clock
        self._lock = threading.RLock()
        self._turns: OrderedDict[str, int] = OrderedDict()
        self._recent_ids: OrderedDict[str, deque[str]] = OrderedDict()
        self._last_sent: OrderedDict[str, dict[str, tuple[float, int]]] = OrderedDict()
        self._last_borrow: OrderedDict[str, tuple[float, int]] = OrderedDict()

    def _scope_state(self, scope_key: str) -> tuple[int, deque[str], dict[str, tuple[float, int]]]:
        key = str(scope_key or "default").strip() or "default"
        turn_no = self._turns.get(key, 0)
        recent = self._recent_ids.get(key)
        if recent is None:
            recent = deque(maxlen=self.recent_window)
            self._recent_ids[key] = recent
        last_map = self._last_sent.get(key)
        if last_map is None:
            last_map = {}
            self._last_sent[key] = last_map
        self._turns[key] = turn_no
        self._turns.move_to_end(key)
        self._recent_ids.move_to_end(key)
        self._last_sent.move_to_end(key)
        if key in self._last_borrow:
            self._last_borrow.move_to_end(key)
        while len(self._turns) > self._max_scopes:
            oldest, _ = self._turns.popitem(last=False)
            self._recent_ids.pop(oldest, None)
            self._last_sent.pop(oldest, None)
            self._last_borrow.pop(oldest, None)
        return turn_no, recent, last_map

    def record_turn(self, scope_key: str) -> int:
        """Advance the turn counter for ``scope_key``."""
        with self._lock:
            key = str(scope_key or "default").strip() or "default"
            turn_no, _, _ = self._scope_state(key)
            next_turn = turn_no + 1
            self._turns[key] = next_turn
            return next_turn

    def record_sent(
        self,
        scope_key: str,
        item_id: str,
        *,
        now: float | None = None,
        source: str = "catalog",
    ) -> None:
        """Record that ``item_id`` was sent in ``scope_key`` for cooldown & non-repeat."""
        cleaned_id = str(item_id or "").strip()
        if not cleaned_id:
            return
        ts = float(self._clock() if now is None else now)
        with self._lock:
            key = str(scope_key or "default").strip() or "default"
            turn_no, recent, last_map = self._scope_state(key)
            recent.append(cleaned_id)
            last_map[cleaned_id] = (ts, turn_no)
            if source == "context_borrow":
                self._last_borrow[key] = (ts, turn_no)
            if len(last_map) > 256:
                oldest_id = min(last_map, key=lambda iid: last_map[iid][0])
                last_map.pop(oldest_id, None)

    def recent_sent_ids(self, scope_key: str) -> tuple[str, ...]:
        with self._lock:
            key = str(scope_key or "default").strip() or "default"
            recent = self._recent_ids.get(key)
            return tuple(recent) if recent is not None else ()

    def _evaluate_context_borrow(
        self,
        borrowed_pool: Sequence[dict[str, Any]],
        *,
        recent_set: set[str],
        last_sent_id: str,
        last_borrow: tuple[float, int] | None,
        turn_no: int,
        ts: float,
        query_emotion_vector: Sequence[float] | None,
        query_content_vector: Sequence[float] | None,
        emotion_weight: float,
        content_weight: float,
        catalog_matched: bool,
        widened_cooldown: bool,
        borrow_probability: float,
        rng: random.Random,
    ) -> tuple[dict[str, Any], str, float] | None:
        if not borrowed_pool:
            return None
        if last_borrow is not None:
            sec_since = max(0.0, ts - last_borrow[0])
            turns_since = max(0, turn_no - last_borrow[1])
            if (
                turns_since < self.context_borrow_cooldown_turns
                and sec_since < self.context_borrow_cooldown_seconds
            ):
                return None

        eligible = [
            item for item in borrowed_pool
            if _item_id(item) not in recent_set and _item_id(item) != last_sent_id
        ]
        if not eligible:
            return None

        # Rank borrowed stickers: prefer vectors when present, otherwise meme-wave
        # (reuse_count >= 2) and newest recency within the 10-minute TTL window.
        best_item: dict[str, Any] | None = None
        best_score = -1.0
        has_vectors = (
            (query_emotion_vector is not None or query_content_vector is not None)
            and any(
                item.get("emotion_vector") is not None or item.get("content_vector") is not None
                for item in eligible
            )
        )
        if has_vectors:
            scored = score_candidates_dual_space(
                eligible,
                query_emotion_vector=query_emotion_vector,
                query_content_vector=query_content_vector,
                emotion_weight=emotion_weight,
                content_weight=content_weight,
            )
            scored.sort(key=lambda it: (-float(it.get("dual_score", 0.0) or 0.0), _item_id(it)))
            best_item = scored[0]
            best_score = float(best_item.get("dual_score", 0.0) or 0.0)
            if best_score < DEFAULT_POST_REPLY_STICKER_EMOTION_FLOOR:
                return None
        else:
            for rank_idx, item in enumerate(eligible):
                reuse = max(1, int(item.get("reuse_count", 1) or 1))
                obs = item.get("observed_at")
                age = max(0.0, ts - float(obs)) if isinstance(obs, (int, float)) else 0.0
                freshness = max(0.0, 1.0 - min(1.0, age / self.context_borrow_ttl_seconds))
                # Purely structural recency + meme-wave score in [0.76, 0.94]
                score = 0.78 + 0.08 * freshness + (0.06 if reuse >= 2 else 0.0) + 0.002 * rank_idx
                if score > best_score:
                    best_score = score
                    best_item = item

        if best_item is None:
            return None

        reuse_count = max(1, int(best_item.get("reuse_count", 1) or 1))
        base_prob = max(0.0, min(1.0, float(borrow_probability)))
        if reuse_count >= 2:
            effective_prob = min(0.85, max(base_prob, 0.50))
        elif not catalog_matched:
            effective_prob = base_prob
        elif widened_cooldown:
            effective_prob = min(0.75, base_prob * 1.25)
        else:
            effective_prob = min(0.45, base_prob * 0.85)

        if effective_prob <= 0.0 or (effective_prob < 1.0 and rng.random() >= effective_prob):
            return None
        return best_item, _item_id(best_item), min(0.99, round(best_score, 6))

    def match(
        self,
        *,
        scope_key: str,
        reply_text: str,
        candidates: Sequence[Mapping[str, Any]],
        query_emotion_vector: Sequence[float] | None = None,
        query_content_vector: Sequence[float] | None = None,
        sticker_pref_signal: str = "neutral",
        turn_posture: str = "casual",
        already_has_media: bool = False,
        min_score: float | None = None,
        send_probability: float | None = None,
        emotion_weight: float = DUAL_SPACE_EMOTION_WEIGHT,
        content_weight: float = DUAL_SPACE_CONTENT_WEIGHT,
        top_k: int = DEFAULT_POST_REPLY_STICKER_TOP_K,
        margin: float | None = None,
        widened_margin: float | None = None,
        placement_mode: str = DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE,
        allow_standalone: bool = True,
        context_borrow_enabled: bool = DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED,
        context_borrowed_stickers: Sequence[ContextBorrowedSticker | Mapping[str, Any]] = (),
        context_borrow_probability: float = DEFAULT_CONTEXT_BORROW_PROBABILITY,
        now: float | None = None,
        seed: Any = None,
        record_selection: bool = True,
    ) -> PostReplyStickerDecision:
        """Select a post-reply sticker in pure math (<15ms) with zero extra LLM calls."""
        started = time.perf_counter()

        def _done(
            selected: bool,
            reason: str,
            *,
            item_id: str = "",
            score: float = 0.0,
            cand=None,
            placement: str = "after_text",
            source: str = "catalog",
            widened: bool = False,
            delivery_mode: str = "separate_message",
            delay_seconds: float = 0.0,
        ):
            elapsed_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
            eff_delay = float(delay_seconds)
            if selected and placement == "after_text" and eff_delay <= 0.0:
                eff_delay = compute_post_reply_sticker_delay_seconds(
                    seed=f"{scope_key}:{item_id}:{seed if seed is not None else reply_text[:48]}"
                )
            eff_mode = delivery_mode if selected else "separate_message"
            return PostReplyStickerDecision(
                selected=selected,
                item_id=item_id,
                score=round(float(score), 6),
                elapsed_ms=round(elapsed_ms, 3),
                reason=reason,
                candidate=cand,
                placement=placement,
                source=source,
                widened_cooldown=widened,
                delivery_mode=eff_mode,
                delay_seconds=eff_delay if selected else 0.0,
            )

        if already_has_media:
            return _done(False, "reply_already_has_media")
        if not isinstance(reply_text, str) or not reply_text.strip():
            return _done(False, "empty_reply_text")
        pref = str(sticker_pref_signal or "neutral").strip().lower()
        if pref == "opt_out":
            return _done(False, "user_opt_out")
        posture = str(turn_posture or "casual").strip().lower()
        if posture in SUPPRESSED_TURN_POSTURES:
            return _done(False, f"suppressed_posture:{posture}")

        ts = float(self._clock() if now is None else now)
        borrowed_pool = (
            _normalize_borrowed_entries(
                context_borrowed_stickers,
                ts=ts,
                ttl_seconds=self.context_borrow_ttl_seconds,
            )
            if context_borrow_enabled
            else []
        )

        has_catalog = bool(candidates)
        if not has_catalog and not borrowed_pool:
            return _done(False, "empty_catalog")

        catalog_scorable = has_catalog and (
            query_emotion_vector is not None
            or query_content_vector is not None
            or any(
                isinstance(c.get("score"), (int, float)) or isinstance(c.get("dual_score"), (int, float))
                for c in candidates
            )
        )
        if not catalog_scorable and not borrowed_pool:
            return _done(False, "missing_query_vector")

        threshold = self.min_score if min_score is None else float(min_score)
        prob = self.send_probability if send_probability is None else max(0.0, min(1.0, float(send_probability)))
        rng = _deterministic_rng(seed)
        if prob < 1.0 and rng.random() > prob:
            return _done(False, "probability_skip")

        with self._lock:
            turn_no = self.record_turn(scope_key)
            _, recent_deque, last_map = self._scope_state(scope_key)
            recent_set = set(recent_deque)
            last_sent_id = recent_deque[-1] if recent_deque else ""
            last_snapshot = dict(last_map)
            last_borrow = self._last_borrow.get(str(scope_key or "default").strip() or "default")

        normal_margin = self.margin if margin is None else max(0.0, float(margin))
        wide_margin = max(normal_margin, self.widened_margin if widened_margin is None else float(widened_margin))
        widened_cooldown = False
        catalog_pool: list[tuple[Mapping[str, Any], str, float, float, float]] = []
        catalog_fail_reason = "below_min_score"

        if catalog_scorable:
            enriched = score_candidates_dual_space(
                candidates,
                query_emotion_vector=query_emotion_vector,
                query_content_vector=query_content_vector,
                emotion_weight=emotion_weight,
                content_weight=content_weight,
            )
            # Entry tuple: (item, iid, raw_score, adjusted_score, emotion_score)
            all_scored: list[tuple[Mapping[str, Any], str, float, float, float, float]] = []
            for item in enriched:
                iid = _item_id(item)
                if not iid:
                    continue
                raw_score = float(item.get("dual_score", 0.0) or 0.0)
                if not math.isfinite(raw_score):
                    continue
                payload = item.get("payload") if isinstance(item.get("payload"), Mapping) else {}
                item_emo = item.get("emotion_vector") if item.get("emotion_vector") is not None else payload.get("emotion_vector")
                if query_emotion_vector is not None and item_emo is not None:
                    emo_score = dual_space_similarity(
                        query_emotion_vector=query_emotion_vector,
                        query_content_vector=None,
                        item_emotion_vector=item_emo,
                        item_content_vector=None,
                        fallback_score=raw_score,
                        emotion_weight=1.0,
                        content_weight=0.0,
                    )
                else:
                    emo_score = raw_score
                last_info = last_snapshot.get(iid)
                if last_info is not None:
                    sec_since = max(0.0, ts - last_info[0])
                    turns_since = max(0, turn_no - last_info[1])
                    recovery = dual_cooldown_recovery(
                        seconds_since_last=sec_since,
                        turns_since_last=turns_since,
                        seconds_scale=self.cooldown_seconds,
                        turns_scale=self.cooldown_turns,
                    )
                else:
                    recovery = 1.0
                all_scored.append((item, iid, raw_score, raw_score * recovery, float(emo_score), recovery))

            if all_scored:
                all_scored.sort(key=lambda e: (-e[2], e[1]))
                top_entry = all_scored[0]
                top_id, top_raw, top_recovery = top_entry[1], top_entry[2], top_entry[5]

                if top_raw >= threshold:
                    top_in_cooldown = (top_id in recent_set) or (top_recovery < 0.85)
                    normal_cutoff = max(threshold, top_raw - normal_margin)
                    normal_fresh = [
                        (e[0], e[1], e[2], e[3], e[4])
                        for e in all_scored
                        if e[1] not in recent_set and e[2] >= normal_cutoff
                    ]
                    if normal_fresh:
                        catalog_pool = normal_fresh
                    elif top_in_cooldown:
                        # Cooldown adaptive margin widening: 0.10 -> 0.18 while
                        # maintaining a strict emotion similarity floor.
                        emotion_floor = max(
                            DEFAULT_POST_REPLY_STICKER_EMOTION_FLOOR,
                            threshold - max(0.0, wide_margin - normal_margin),
                        )
                        widened_cutoff = max(emotion_floor, top_raw - wide_margin)
                        widened_fresh = [
                            (e[0], e[1], e[2], e[3], e[4])
                            for e in all_scored
                            if e[1] not in recent_set
                            and e[2] >= widened_cutoff
                            and e[4] >= emotion_floor
                        ]
                        if widened_fresh:
                            catalog_pool = widened_fresh
                            widened_cooldown = True

                    if not catalog_pool:
                        # Fallback to cooling candidates clearing threshold,
                        # strictly blocking immediate consecutive duplicate sends.
                        non_consecutive = []
                        for e in all_scored:
                            if e[2] < threshold:
                                continue
                            if e[1] == last_sent_id:
                                last_info = last_snapshot.get(e[1])
                                if last_info is not None:
                                    t_diff = max(0, turn_no - last_info[1])
                                    s_diff = max(0.0, ts - last_info[0])
                                    if t_diff <= 1 and s_diff < self.cooldown_seconds:
                                        continue
                            non_consecutive.append((e[0], e[1], e[2], e[3], e[4]))
                        if non_consecutive:
                            catalog_pool = non_consecutive
                        else:
                            catalog_fail_reason = "cooldown_no_alternative"

        # Evaluate ephemeral group-context sticker borrow ("偷图接梗") when enabled.
        if borrowed_pool:
            borrowed = self._evaluate_context_borrow(
                borrowed_pool,
                recent_set=recent_set,
                last_sent_id=last_sent_id,
                last_borrow=last_borrow,
                turn_no=turn_no,
                ts=ts,
                query_emotion_vector=query_emotion_vector,
                query_content_vector=query_content_vector,
                emotion_weight=emotion_weight,
                content_weight=content_weight,
                catalog_matched=bool(catalog_pool),
                widened_cooldown=widened_cooldown,
                borrow_probability=context_borrow_probability,
                rng=rng,
            )
            if borrowed is not None:
                b_cand, b_id, b_score = borrowed
                placement = choose_post_reply_sticker_placement(
                    placement_mode=placement_mode,
                    reply_text=reply_text,
                    raw_score=b_score,
                    emotion_score=b_score,
                    turn_posture=posture,
                    source="context_borrow",
                    allow_standalone=allow_standalone,
                    rng=rng,
                )
                if record_selection:
                    self.record_sent(scope_key, b_id, now=ts, source="context_borrow")
                return _done(
                    True,
                    "context_borrowed",
                    item_id=b_id,
                    score=b_score,
                    cand=b_cand,
                    placement=placement,
                    source="context_borrow",
                    widened=False,
                )

        if not catalog_pool:
            return _done(False, catalog_fail_reason)

        catalog_pool.sort(key=lambda entry: (-entry[3], -entry[2], entry[1]))
        bounded_pool = catalog_pool[: max(1, int(top_k))]

        chosen_item, chosen_id, chosen_score, _, chosen_emo = _softmax_sample(
            bounded_pool,
            temperature=self.temperature,
            rng=rng,
        )
        placement = choose_post_reply_sticker_placement(
            placement_mode=placement_mode,
            reply_text=reply_text,
            raw_score=chosen_score,
            emotion_score=chosen_emo,
            turn_posture=posture,
            source="catalog",
            allow_standalone=allow_standalone,
            rng=rng,
        )
        if record_selection:
            self.record_sent(scope_key, chosen_id, now=ts, source="catalog")
        return _done(
            True,
            "matched_widened" if widened_cooldown else "matched",
            item_id=chosen_id,
            score=chosen_score,
            cand=chosen_item,
            placement=placement,
            source="catalog",
            widened=widened_cooldown,
        )

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            self._recent_ids.clear()
            self._last_sent.clear()
            self._last_borrow.clear()


__all__ = [
    "ContextBorrowedSticker",
    "DEFAULT_CONTEXT_BORROW_COOLDOWN_SECONDS",
    "DEFAULT_CONTEXT_BORROW_COOLDOWN_TURNS",
    "DEFAULT_CONTEXT_BORROW_MAX_ITEMS",
    "DEFAULT_CONTEXT_BORROW_PROBABILITY",
    "DEFAULT_CONTEXT_BORROW_TTL_SECONDS",
    "DEFAULT_POST_REPLY_STICKER_CONTEXT_BORROW_ENABLED",
    "DEFAULT_POST_REPLY_STICKER_DELAY_MAX_SECONDS",
    "DEFAULT_POST_REPLY_STICKER_DELAY_MIN_SECONDS",
    "DEFAULT_POST_REPLY_STICKER_EMOTION_FLOOR",
    "DEFAULT_POST_REPLY_STICKER_MARGIN",
    "DEFAULT_POST_REPLY_STICKER_MIN_SCORE",
    "DEFAULT_POST_REPLY_STICKER_PLACEMENT_MODE",
    "DEFAULT_POST_REPLY_STICKER_PROBABILITY",
    "DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW",
    "DEFAULT_POST_REPLY_STICKER_TOP_K",
    "DEFAULT_POST_REPLY_STICKER_WIDENED_MARGIN",
    "GroupStickerBorrowBuffer",
    "POST_REPLY_STICKER_PLACEMENTS",
    "POST_REPLY_STICKER_PLACEMENT_MODES",
    "PostReplyStickerDecision",
    "PostReplyStickerMatcher",
    "SUPPRESSED_TURN_POSTURES",
    "choose_post_reply_sticker_placement",
    "compute_post_reply_sticker_delay_seconds",
    "normalize_post_reply_sticker_placement_mode",
]
