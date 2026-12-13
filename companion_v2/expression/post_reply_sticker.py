"""Zero-extra-LLM-round (<10ms) post-reply sticker matcher.

Clean-room pure domain module (zero host / AstrBot imports, zero hardcoded NLP
wordlists, zero NSFW censorship, zero restrictions on public-group affectionate
reactions). Reuses the dual-space vector cosine similarity and temperature
Softmax anti-repeat math from ``companion_v2.expression.reactions``.

Flow:
1. Fast guards: opt-out preference (``sticker_pref_signal == "opt_out"``),
   inappropriate turn posture (``serious | distressed | hostile``), empty
   catalog, or reply already carrying an image/sticker -> immediate skip.
2. Pure math dual-space vector scoring against pre-embedded candidate stickers
   using the turn's cached query emotion/content vectors (0 extra LLM/VLM calls).
3. Strict high-precision floor (``min_score = 0.74``) + dual cooldown recovery
   + recent-window non-repeat guard (avoiding repeating any of the last 3 sent
   stickers whenever alternative candidates clear ``min_score``).
4. Temperature Softmax sampling (``temperature = 0.05``) for natural variety.
"""

from __future__ import annotations

from collections import OrderedDict, deque
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import hashlib
import math
import random
import threading
import time
from typing import Any

from companion_v2.expression.reactions import (
    COOLDOWN_SECONDS_SCALE,
    COOLDOWN_TURNS_SCALE,
    DUAL_SPACE_CONTENT_WEIGHT,
    DUAL_SPACE_EMOTION_WEIGHT,
    SOFTMAX_TEMPERATURE,
    dual_cooldown_recovery,
    score_candidates_dual_space,
)


DEFAULT_POST_REPLY_STICKER_MIN_SCORE = 0.74
DEFAULT_POST_REPLY_STICKER_PROBABILITY = 0.38
DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW = 3
DEFAULT_POST_REPLY_STICKER_TOP_K = 10
SUPPRESSED_TURN_POSTURES = frozenset({"serious", "distressed", "hostile"})
_MAX_TRACKED_SCOPES = 256


@dataclass(frozen=True)
class PostReplyStickerDecision:
    """Result of evaluating whether to attach a post-reply sticker."""

    selected: bool
    item_id: str = ""
    score: float = 0.0
    elapsed_ms: float = 0.0
    reason: str = ""
    candidate: Mapping[str, Any] | None = None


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
    scored_items: Sequence[tuple[Mapping[str, Any], str, float, float]],
    *,
    temperature: float = SOFTMAX_TEMPERATURE,
    rng: random.Random,
) -> tuple[Mapping[str, Any], str, float, float]:
    """Sample one candidate by temperature Softmax over ``adjusted_score``."""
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


class PostReplyStickerMatcher:
    """Stateful per-scope <10ms post-reply sticker matcher with non-repeat cooldown."""

    def __init__(
        self,
        *,
        min_score: float = DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
        send_probability: float = DEFAULT_POST_REPLY_STICKER_PROBABILITY,
        recent_window: int = DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW,
        temperature: float = SOFTMAX_TEMPERATURE,
        cooldown_seconds: float = COOLDOWN_SECONDS_SCALE,
        cooldown_turns: float = COOLDOWN_TURNS_SCALE,
        max_scopes: int = _MAX_TRACKED_SCOPES,
        clock=time.monotonic,
    ) -> None:
        self.min_score = float(min_score)
        self.send_probability = max(0.0, min(1.0, float(send_probability)))
        self.recent_window = max(1, int(recent_window))
        self.temperature = max(1e-4, float(temperature))
        self.cooldown_seconds = max(1.0, float(cooldown_seconds))
        self.cooldown_turns = max(1.0, float(cooldown_turns))
        self._max_scopes = max(16, int(max_scopes))
        self._clock = clock
        self._lock = threading.RLock()
        self._turns: OrderedDict[str, int] = OrderedDict()
        self._recent_ids: OrderedDict[str, deque[str]] = OrderedDict()
        self._last_sent: OrderedDict[str, dict[str, tuple[float, int]]] = OrderedDict()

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
        while len(self._turns) > self._max_scopes:
            oldest, _ = self._turns.popitem(last=False)
            self._recent_ids.pop(oldest, None)
            self._last_sent.pop(oldest, None)
        return turn_no, recent, last_map

    def record_turn(self, scope_key: str) -> int:
        """Advance the turn counter for ``scope_key``."""
        with self._lock:
            key = str(scope_key or "default").strip() or "default"
            turn_no, _, _ = self._scope_state(key)
            next_turn = turn_no + 1
            self._turns[key] = next_turn
            return next_turn

    def record_sent(self, scope_key: str, item_id: str, *, now: float | None = None) -> None:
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
            if len(last_map) > 256:
                oldest_id = min(last_map, key=lambda iid: last_map[iid][0])
                last_map.pop(oldest_id, None)

    def recent_sent_ids(self, scope_key: str) -> tuple[str, ...]:
        with self._lock:
            key = str(scope_key or "default").strip() or "default"
            recent = self._recent_ids.get(key)
            return tuple(recent) if recent is not None else ()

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
        now: float | None = None,
        seed: Any = None,
        record_selection: bool = True,
    ) -> PostReplyStickerDecision:
        """Select a post-reply sticker in pure math (<10ms) with zero extra LLM calls."""
        started = time.perf_counter()

        def _done(selected: bool, reason: str, *, item_id: str = "", score: float = 0.0, cand=None):
            elapsed_ms = max(0.0, (time.perf_counter() - started) * 1000.0)
            return PostReplyStickerDecision(
                selected=selected,
                item_id=item_id,
                score=round(float(score), 6),
                elapsed_ms=round(elapsed_ms, 3),
                reason=reason,
                candidate=cand,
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
        if not candidates:
            return _done(False, "empty_catalog")
        if query_emotion_vector is None and query_content_vector is None:
            # Allow pre-scored candidates only if they already carry numeric scores.
            if not any(isinstance(c.get("score"), (int, float)) or isinstance(c.get("dual_score"), (int, float)) for c in candidates):
                return _done(False, "missing_query_vector")

        threshold = self.min_score if min_score is None else float(min_score)
        prob = self.send_probability if send_probability is None else max(0.0, min(1.0, float(send_probability)))
        rng = _deterministic_rng(seed)
        if prob < 1.0 and rng.random() > prob:
            return _done(False, "probability_skip")

        ts = float(self._clock() if now is None else now)
        with self._lock:
            turn_no = self.record_turn(scope_key)
            _, recent_deque, last_map = self._scope_state(scope_key)
            recent_set = set(recent_deque)
            last_snapshot = dict(last_map)

        enriched = score_candidates_dual_space(
            candidates,
            query_emotion_vector=query_emotion_vector,
            query_content_vector=query_content_vector,
            emotion_weight=emotion_weight,
            content_weight=content_weight,
        )

        passing: list[tuple[Mapping[str, Any], str, float, float]] = []
        for item in enriched:
            iid = _item_id(item)
            if not iid:
                continue
            raw_score = float(item.get("dual_score", 0.0) or 0.0)
            if not math.isfinite(raw_score) or raw_score < threshold:
                continue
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
            passing.append((item, iid, raw_score, raw_score * recovery))

        if not passing:
            return _done(False, "below_min_score")

        # Hard non-repeat preference across the last ``recent_window`` (default 3) sends
        # whenever at least one alternative sticker clears ``min_score``.
        non_recent = [entry for entry in passing if entry[1] not in recent_set]
        pool = non_recent if non_recent else passing
        pool.sort(key=lambda entry: (-entry[3], -entry[2], entry[1]))
        bounded_pool = pool[: max(1, int(top_k))]

        chosen_item, chosen_id, chosen_score, _ = _softmax_sample(
            bounded_pool,
            temperature=self.temperature,
            rng=rng,
        )
        if record_selection:
            self.record_sent(scope_key, chosen_id, now=ts)
        return _done(True, "matched", item_id=chosen_id, score=chosen_score, cand=chosen_item)

    def clear(self) -> None:
        with self._lock:
            self._turns.clear()
            self._recent_ids.clear()
            self._last_sent.clear()


__all__ = [
    "DEFAULT_POST_REPLY_STICKER_MIN_SCORE",
    "DEFAULT_POST_REPLY_STICKER_PROBABILITY",
    "DEFAULT_POST_REPLY_STICKER_RECENT_WINDOW",
    "DEFAULT_POST_REPLY_STICKER_TOP_K",
    "PostReplyStickerDecision",
    "PostReplyStickerMatcher",
    "SUPPRESSED_TURN_POSTURES",
]
