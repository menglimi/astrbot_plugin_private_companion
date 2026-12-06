"""Sentence-streamed LLM -> 2-worker ordered TTS pipeline for Together voice calls.

Eliminates full-response dead-air buffering during realtime voice calls by:
1. Filtering incremental LLM tokens in real time so reasoning/protocol blocks
   (``<think>``, ``<thinking>``, ``<pc_meta>``, ``<pc_reaction_expression>``,
   ``<together-call>``, ``<together-work-state>``, fenced code, DSML markers)
   are never spoken aloud while ``<pc_tts>`` multilingual blocks are honored.
2. Splitting filtered prose into natural CJK / English / Japanese sentences at
   punctuation boundaries with a weighted minimum-length guard so tiny fragments
   are not choppy, plus a soft-clause fallback for long run-on sentences.
3. Synthesizing up to 2 sentences concurrently while emitting audio chunks in
   strict sequence order (``seq = 0, 1, 2, ...``).
4. Supporting immediate cancellation wired to ``room.cancel_generation()`` so
   hardware-AEC barge-in aborts pending TTS worker tasks in <50ms.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any, Awaitable, Callable

DEFAULT_TTS_WORKERS = 2
DEFAULT_QUEUE_MAXSIZE = 16
DEFAULT_MIN_SPOKEN_UNITS = 12  # ~6 CJK/kana chars or ~12 Latin/digit chars
DEFAULT_SOFT_CLAUSE_UNITS = 160
DEFAULT_HARD_MAX_UNITS = 240

_SUPPRESSED_BLOCK_TAGS = frozenset({
    "think",
    "thinking",
    "pc_meta",
    "pc_reaction_expression",
    "pc_closing",
    "pc_boundary_flag",
    "pc_harassment_flag",
    "pc_member_safety",
    "together-call",
    "together-work-state",
    "system_reminder",
    "core_memory",
    "reference_data",
    "private_companion_context",
    "personality_sync",
    "timer",
})

_DIRECT_TTS_TAG_RE = re.compile(r"^(?:p[\s._-]*c{1,2}[\s._-]*(?:tts|voice)|t{2,}s)$", re.IGNORECASE)
_TAG_PARSE_RE = re.compile(
    r"^(?:<|＜|&lt;)\s*(?P<close>/?)\s*"
    r"(?:(?P<dsml>(?:[|｜]\s*){1,4}DSML(?:[|｜]\s*){1,4}[A-Za-z_][A-Za-z0-9_.-]*)"
    r"|(?P<name>[A-Za-z][A-Za-z0-9_.-]*))"
    r"(?P<rest>[^>＞]*?)(?P<self_close>/?)\s*(?:>|＞|&gt;)$",
    re.IGNORECASE | re.DOTALL,
)
_PC_ANY_TAG_RE = re.compile(r"^p[\s._-]*c{1,2}[\s._-]+[A-Za-z0-9_.\-]+$", re.IGNORECASE)
_IMAGE_TOOL_LINE_RE = re.compile(r"\[Image from tool[^\n]*", re.IGNORECASE)
_SILENT_TOKEN_RE = re.compile(r"\[(?:SILENT|保持安静)\]", re.IGNORECASE)
_MARKDOWN_NOISE_RE = re.compile(r"[`*_>#]+")
_WHITESPACE_RE = re.compile(r"\s+")

_ABBREVIATIONS = frozenset({
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st",
    "vs", "etc", "no", "fig", "vol", "inc", "ltd", "co",
    "e.g", "i.e", "u.s", "u.k",
})

_CLOSING_TRAILERS = frozenset("”’」』）】》\"'])")
_STRONG_PUNCT = frozenset("。！？!?…\n")
_SOFT_CLAUSE_PUNCT = frozenset("，,;；:：、—–")


def _normalize_tag_name(raw: str) -> str:
    return re.sub(r"[\s.]+", "_", raw.strip()).lower()


def _is_direct_tts_tag(raw_name: str) -> bool:
    return bool(_DIRECT_TTS_TAG_RE.fullmatch(str(raw_name or "").strip()))


def _is_suppressed_tag(raw_name: str) -> bool:
    if _is_direct_tts_tag(raw_name):
        return False
    norm = _normalize_tag_name(raw_name)
    if norm in _SUPPRESSED_BLOCK_TAGS:
        return True
    if norm.startswith("pc_") or norm.startswith("pc-"):
        return True
    return bool(_PC_ANY_TAG_RE.fullmatch(str(raw_name or "").strip()))


def _is_cjk_or_kana(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3040 <= code <= 0x30FF  # Hiragana & Katakana
        or 0x3400 <= code <= 0x4DBF  # CJK Ext A
        or 0x4E00 <= code <= 0x9FFF  # CJK Unified Ideographs
        or 0xAC00 <= code <= 0xD7AF  # Hangul Syllables
        or 0xF900 <= code <= 0xFAFF  # CJK Compatibility Ideographs
    )


def spoken_units(text: str) -> int:
    """Weighted speakable length: CJK/kana/hangul = 2, Latin/digit = 1, punct/space = 0."""
    total = 0
    for ch in text:
        if _is_cjk_or_kana(ch):
            total += 2
        elif ch.isalnum():
            total += 1
    return total


def normalize_spoken_chunk(text: str) -> str:
    """Clean one spoken sentence chunk for TTS while preserving natural punctuation."""
    cleaned = _IMAGE_TOOL_LINE_RE.sub("", str(text or ""))
    cleaned = _SILENT_TOKEN_RE.sub("", cleaned)
    cleaned = _MARKDOWN_NOISE_RE.sub("", cleaned)
    cleaned = _WHITESPACE_RE.sub(" ", cleaned).strip()
    if spoken_units(cleaned) <= 0:
        return ""
    return cleaned[:600]


class StreamProtocolFilter:
    """Incremental filter that strips invisible protocol/reasoning blocks from LLM deltas.

    Preserves ordinary prose with zero unnecessary buffering, holds back only
    ambiguous partial tag/fence prefixes across chunk boundaries, strips all
    ``<think>`` / ``<thinking>`` / ``<pc_*>`` / ``<together-*>`` / DSML / code
    fence blocks, and honors ``<pc_tts>...</pc_tts>`` direct multilingual speech.
    """

    def __init__(self) -> None:
        self._pending: str = ""
        self._suppressed_tag: str = ""
        self._in_code_fence: bool = False
        self._in_direct_tts: bool = False
        self._used_direct_tts: bool = False
        self._in_image_tool_line: bool = False

    @property
    def used_direct_tts(self) -> bool:
        return self._used_direct_tts

    def feed(self, delta: str) -> str:
        if not delta:
            return ""
        self._pending += str(delta)
        return self._drain(final=False)

    def flush(self) -> str:
        return self._drain(final=True)

    def _can_emit_prose(self) -> bool:
        if self._suppressed_tag or self._in_code_fence or self._in_image_tool_line:
            return False
        if self._used_direct_tts and not self._in_direct_tts:
            return False
        return True

    def _emit_segment(self, out: list[str], segment: str) -> None:
        if segment and self._can_emit_prose():
            out.append(segment)

    @staticmethod
    def _find_tag_start(text: str, pos: int) -> tuple[int, str]:
        best_idx = -1
        best_delim = ""
        for delim in ("<", "＜", "&lt;"):
            idx = text.find(delim, pos)
            if idx != -1 and (best_idx == -1 or idx < best_idx):
                best_idx = idx
                best_delim = delim
        return best_idx, best_delim

    @staticmethod
    def _find_tag_end(text: str, start: int, delim: str) -> tuple[int, int]:
        search_from = start + len(delim)
        if delim == "&lt;":
            end = text.find("&gt;", search_from)
            return (end, end + 4) if end != -1 else (-1, -1)
        gt = text.find(">", search_from)
        fgt = text.find("＞", search_from)
        if gt == -1 and fgt == -1:
            return (-1, -1)
        if gt != -1 and (fgt == -1 or gt < fgt):
            return (gt, gt + 1)
        return (fgt, fgt + 1)

    @staticmethod
    def _could_be_tag_prefix(fragment: str, delim: str) -> bool:
        after = fragment[len(delim):].lstrip()
        if not after:
            return True
        if len(after) > 512:
            return False
        first = after[0]
        if first in ("/", "!", "|", "｜") or first.isalpha():
            return True
        return False

    def _drain(self, *, final: bool) -> str:
        out: list[str] = []
        buf = self._pending
        pos = 0
        n = len(buf)

        while pos < n:
            if self._in_image_tool_line:
                nl = buf.find("\n", pos)
                if nl == -1:
                    pos = n
                    break
                self._in_image_tool_line = False
                pos = nl + 1
                continue

            if self._in_code_fence:
                fence_idx = buf.find("```", pos)
                if fence_idx == -1:
                    if not final and buf.endswith("``"):
                        pos = n - 2
                    elif not final and buf.endswith("`"):
                        pos = n - 1
                    else:
                        pos = n
                    break
                self._in_code_fence = False
                pos = fence_idx + 3
                continue

            if self._suppressed_tag:
                # Inside a suppressed block (e.g. <think>...</think>, <pc_meta>...</pc_meta>).
                tag_idx, delim = self._find_tag_start(buf, pos)
                if tag_idx == -1:
                    if not final:
                        # Keep trailing partial "&lt" if present.
                        keep = self._partial_entity_tail_len(buf, pos)
                        pos = n - keep
                    else:
                        pos = n
                    break
                _, tag_end = self._find_tag_end(buf, tag_idx, delim)
                if tag_end == -1:
                    if not final and self._could_be_tag_prefix(buf[tag_idx:], delim):
                        pos = tag_idx
                    else:
                        pos = n
                    break
                token = buf[tag_idx:tag_end]
                parsed = _TAG_PARSE_RE.match(token)
                if parsed and parsed.group("close"):
                    close_norm = _normalize_tag_name(parsed.group("dsml") or parsed.group("name"))
                    if close_norm == self._suppressed_tag or (
                        self._suppressed_tag in {"think", "thinking"} and close_norm in {"think", "thinking"}
                    ):
                        self._suppressed_tag = ""
                    pos = tag_end
                else:
                    # Advance past only this '<' so expressions like "<think>a < 5</think>"
                    # still detect the closing tag cleanly.
                    pos = tag_idx + len(delim)
                continue

            # Normal or direct-TTS mode: find earliest special marker among tag, ``` fence, or [Image from tool
            tag_idx, delim = self._find_tag_start(buf, pos)
            fence_idx = buf.find("```", pos)
            img_idx = buf.lower().find("[image from tool", pos)

            candidates = [idx for idx in (tag_idx, fence_idx, img_idx) if idx != -1]
            if not candidates:
                # Check for incomplete special markers at the tail of buf when not final.
                hold = 0 if final else self._tail_hold_len(buf, pos)
                emit_end = n - hold
                self._emit_segment(out, buf[pos:emit_end])
                pos = emit_end
                break

            earliest = min(candidates)
            if earliest > pos:
                self._emit_segment(out, buf[pos:earliest])
                pos = earliest

            if earliest == img_idx:
                self._in_image_tool_line = True
                pos = earliest + len("[image from tool")
                continue

            if earliest == fence_idx:
                self._in_code_fence = True
                pos = earliest + 3
                continue

            # Must be a tag start at earliest == tag_idx.
            _, tag_end = self._find_tag_end(buf, tag_idx, delim)
            if tag_end == -1:
                if not final and self._could_be_tag_prefix(buf[tag_idx:], delim):
                    pos = tag_idx
                    break
                # Either final or clearly not a tag (e.g. "3 < 5"):
                # if final and looks like an unclosed suppressed protocol tag (e.g. "<pc_meta..."), drop it.
                if final and self._looks_like_truncated_protocol(buf[tag_idx:], delim):
                    pos = n
                    break
                self._emit_segment(out, delim)
                pos = tag_idx + len(delim)
                continue

            token = buf[tag_idx:tag_end]
            parsed = _TAG_PARSE_RE.match(token)
            if not parsed:
                # Literal "<...>" that is not a recognized XML-like tag.
                self._emit_segment(out, delim)
                pos = tag_idx + len(delim)
                continue

            dsml_tag = parsed.group("dsml")
            raw_name = dsml_tag or parsed.group("name")
            is_close = bool(parsed.group("close"))
            is_self_close = bool(parsed.group("self_close"))
            norm_name = _normalize_tag_name(raw_name)

            if _is_direct_tts_tag(raw_name):
                if is_close:
                    self._in_direct_tts = False
                elif not is_self_close:
                    self._in_direct_tts = True
                    self._used_direct_tts = True
                pos = tag_end
                continue

            if dsml_tag or _is_suppressed_tag(raw_name):
                if not is_close and not is_self_close and norm_name not in {"together-call", "pc_closing", "pc_boundary_flag", "pc_harassment_flag"}:
                    self._suppressed_tag = norm_name
                pos = tag_end
                continue

            # Unknown benign angle-bracket expression (e.g. "<3"): emit literally.
            self._emit_segment(out, token)
            pos = tag_end

        self._pending = buf[pos:] if pos < n else ""
        if final:
            self._pending = ""
        return "".join(out)

    @staticmethod
    def _partial_entity_tail_len(buf: str, pos: int) -> int:
        tail = buf[max(pos, len(buf) - 4):]
        for prefix in ("&lt;", "&lt", "&l", "&"):
            if tail.endswith(prefix) and prefix != "&lt;":
                return len(prefix)
        return 0

    @classmethod
    def _tail_hold_len(cls, buf: str, pos: int) -> int:
        sub = buf[pos:]
        if not sub:
            return 0
        # Hold incomplete ``` fence
        if sub.endswith("``"):
            return 2
        if sub.endswith("`"):
            return 1
        # Hold incomplete &lt; entity
        ent = cls._partial_entity_tail_len(buf, pos)
        if ent:
            return ent
        # Hold incomplete "[Image from tool" prefix
        lower = sub.lower()
        marker = "[image from tool"
        max_check = min(len(marker) - 1, len(lower))
        for length in range(max_check, 0, -1):
            if marker.startswith(lower[-length:]):
                return length
        return 0

    @staticmethod
    def _looks_like_truncated_protocol(fragment: str, delim: str) -> bool:
        body = fragment[len(delim):].lstrip()
        if body.startswith("/"):
            body = body[1:].lstrip()
        if re.match(r"^(?:[|｜]\s*){1,4}DSML", body, flags=re.IGNORECASE):
            return True
        m = re.match(r"^([A-Za-z][A-Za-z0-9_.-]*)", body)
        if not m:
            return False
        name = m.group(1)
        if _is_suppressed_tag(name) or _is_direct_tts_tag(name):
            return True
        low = name.lower()
        return any(
            tag.startswith(low)
            for tag in ("think", "thinking", "pc_meta", "pc_tts", "pc_reaction", "together-call", "together-work-state")
        )


class SentenceChunker:
    """Accumulate filtered text and yield natural CJK / English / Japanese sentences."""

    def __init__(
        self,
        *,
        min_units: int = DEFAULT_MIN_SPOKEN_UNITS,
        soft_clause_units: int = DEFAULT_SOFT_CLAUSE_UNITS,
        hard_max_units: int = DEFAULT_HARD_MAX_UNITS,
    ) -> None:
        self.min_units = max(2, int(min_units))
        self.soft_clause_units = max(self.min_units * 2, int(soft_clause_units))
        self.hard_max_units = max(self.soft_clause_units + 20, int(hard_max_units))
        self._buf: str = ""

    def feed(self, text: str) -> list[str]:
        if not text:
            return []
        self._buf += str(text)
        return self._extract(final=False)

    def flush(self) -> list[str]:
        return self._extract(final=True)

    @staticmethod
    def _is_decimal_dot(buf: str, idx: int) -> bool:
        prev_digit = idx > 0 and buf[idx - 1].isdigit()
        next_digit = idx + 1 < len(buf) and buf[idx + 1].isdigit()
        return prev_digit and next_digit

    @staticmethod
    def _is_abbreviation_dot(buf: str, idx: int) -> bool:
        start = idx - 1
        while start >= 0 and (buf[start].isalpha() or buf[start] == "."):
            start -= 1
        token = buf[start + 1:idx].lower()
        return token in _ABBREVIATIONS

    def _find_strong_boundary(self, buf: str, *, final: bool) -> int:
        """Return end index (exclusive) of the earliest valid strong sentence boundary, or -1."""
        n = len(buf)
        i = 0
        while i < n:
            ch = buf[i]
            is_boundary = False
            end = i + 1

            if ch in _STRONG_PUNCT:
                while end < n and buf[end] in _STRONG_PUNCT:
                    end += 1
                if not final and end == n and ch in {"!", "?", "…"}:
                    # Wait briefly only for trailing closing quotes / repeated punctuation?
                    # For strong CJK/EN terminators at chunk end, check if enough units already exist:
                    # wait if buf ends with ASCII '.' (handled below), emit immediately for 。！？!?…\n!
                    pass
                is_boundary = True
            elif ch == ".":
                # Check ellipsis (".." / "...") vs period
                run_end = i + 1
                while run_end < n and buf[run_end] == ".":
                    run_end += 1
                dot_count = run_end - i
                if dot_count >= 2:
                    if not final and run_end == n:
                        return -1  # Might still receive 3rd dot or closing quote
                    end = run_end
                    is_boundary = True
                else:
                    # Single ASCII period: need 1-char lookahead when not final to rule out "3.14" or "..."
                    if not final and run_end == n:
                        return -1
                    if self._is_decimal_dot(buf, i) or self._is_abbreviation_dot(buf, i):
                        i = run_end
                        continue
                    next_ch = buf[run_end] if run_end < n else ""
                    if next_ch and not (next_ch.isspace() or next_ch in _CLOSING_TRAILERS or _is_cjk_or_kana(next_ch)):
                        i = run_end
                        continue
                    end = run_end
                    is_boundary = True

            if is_boundary:
                while end < n and buf[end] in _CLOSING_TRAILERS:
                    end += 1
                candidate = buf[:end]
                if spoken_units(candidate) >= self.min_units:
                    return end
                i = end
                continue
            i += 1
        return -1

    def _find_soft_boundary(self, buf: str) -> int:
        """Split an overly long run-on buffer at the latest soft clause delimiter."""
        if spoken_units(buf) < self.soft_clause_units:
            return -1
        for idx in range(len(buf) - 1, -1, -1):
            if buf[idx] in _SOFT_CLAUSE_PUNCT:
                end = idx + 1
                while end < len(buf) and buf[end] in _CLOSING_TRAILERS:
                    end += 1
                if spoken_units(buf[:end]) >= self.min_units:
                    return end
        if spoken_units(buf) >= self.hard_max_units:
            for idx in range(len(buf) - 1, -1, -1):
                if buf[idx].isspace() and spoken_units(buf[:idx]) >= self.min_units:
                    return idx + 1
            return len(buf)
        return -1

    def _extract(self, *, final: bool) -> list[str]:
        sentences: list[str] = []
        while self._buf:
            cut = self._find_strong_boundary(self._buf, final=final)
            if cut == -1 and not final:
                cut = self._find_soft_boundary(self._buf)
            if cut == -1:
                break
            chunk = normalize_spoken_chunk(self._buf[:cut])
            self._buf = self._buf[cut:].lstrip()
            if chunk:
                sentences.append(chunk)
        if final and self._buf:
            tail = normalize_spoken_chunk(self._buf)
            self._buf = ""
            if tail:
                sentences.append(tail)
        return sentences


@dataclass(slots=True)
class SynthesizedSentence:
    seq: int
    sentence: str
    audio_bytes: bytes = b""
    mime_type: str = "audio/wav"
    language: str = "zh-CN"
    audio_path: Path | None = None
    error: BaseException | None = None
    skipped: bool = False
    spoken_text: str = ""


@dataclass(slots=True)
class StreamingTtsSummary:
    sentences_queued: int
    audio_emitted: int
    playback_action_queued: bool
    spoken_text: str
    cancelled: bool
    used_direct_tts: bool


class StreamingTtsPipeline:
    """Bounded 2-worker concurrent TTS synthesizer with strict ordered audio emission."""

    def __init__(
        self,
        *,
        synthesize_fn: Callable[[str, int], Awaitable[SynthesizedSentence]],
        emit_fn: Callable[[int, SynthesizedSentence, bool, str], Awaitable[bool]],
        on_first_sentence: Callable[[], Awaitable[None]] | None = None,
        on_deferred_action: Callable[[str], Awaitable[bool]] | None = None,
        on_drop: Callable[[SynthesizedSentence], Awaitable[None] | None] | None = None,
        max_workers: int = DEFAULT_TTS_WORKERS,
        max_queue_size: int = DEFAULT_QUEUE_MAXSIZE,
        min_spoken_units: int = DEFAULT_MIN_SPOKEN_UNITS,
    ) -> None:
        self._synthesize_fn = synthesize_fn
        self._emit_fn = emit_fn
        self._on_first_sentence = on_first_sentence
        self._on_deferred_action = on_deferred_action
        self._on_drop = on_drop
        self._max_workers = max(1, min(int(max_workers or DEFAULT_TTS_WORKERS), 4))
        self._queue: asyncio.Queue[tuple[int, str] | None] = asyncio.Queue()
        # Include completed sentences awaiting an earlier result in the same bound.
        self._pending_slots = asyncio.Semaphore(max(4, int(max_queue_size)))
        self._filter = StreamProtocolFilter()
        self._chunker = SentenceChunker(min_units=min_spoken_units)

        self._results: dict[int, SynthesizedSentence] = {}
        self._result_event = asyncio.Event()
        self._cancel_event = asyncio.Event()
        self._emit_error: Exception | None = None
        self._worker_tasks: list[asyncio.Task[Any]] = []
        self._emitter_task: asyncio.Task[Any] | None = None
        self._started = False
        self._first_notified = False
        self._input_finished = False
        self._cancelled = False
        self._closed = False

        self._next_enqueue_seq = 0
        self._total_sentences = 0
        self._after_playback_action = ""
        self._received_chunks = 0
        self._audio_emitted = 0
        self._playback_action_queued = False
        self._spoken_sentences: list[str] = []

    @property
    def received_chunks(self) -> bool:
        return self._received_chunks > 0

    @property
    def queued_count(self) -> int:
        return self._next_enqueue_seq

    @property
    def audio_emitted_count(self) -> int:
        return self._audio_emitted

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def _ensure_started(self) -> None:
        if self._started or self._cancelled:
            return
        self._started = True
        for idx in range(self._max_workers):
            self._worker_tasks.append(asyncio.create_task(self._worker_loop(), name=f"together-tts-worker-{idx}"))
        self._emitter_task = asyncio.create_task(self._emit_loop(), name="together-tts-emitter")

    async def _acquire_slot(self) -> bool:
        """Acquire a backpressure slot while aborting immediately on cancellation."""
        if self._cancelled:
            return False
        acquire_task = asyncio.create_task(self._pending_slots.acquire())
        cancel_task = asyncio.create_task(self._cancel_event.wait())
        try:
            done, pending = await asyncio.wait(
                (acquire_task, cancel_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            if self._cancelled or cancel_task in done:
                if acquire_task in done and not acquire_task.cancelled() and acquire_task.exception() is None:
                    self._pending_slots.release()
                return False
            return True
        except BaseException:
            for task in (acquire_task, cancel_task):
                if not task.done():
                    task.cancel()
            await asyncio.gather(acquire_task, cancel_task, return_exceptions=True)
            if acquire_task.done() and not acquire_task.cancelled() and acquire_task.exception() is None:
                self._pending_slots.release()
            raise

    async def _enqueue_sentence(self, sentence: str) -> None:
        if self._cancelled or not sentence:
            return
        self._ensure_started()
        if not self._first_notified and self._on_first_sentence is not None:
            self._first_notified = True
            await self._on_first_sentence()
            if self._cancelled:
                return
        if not await self._acquire_slot():
            return
        if self._cancelled:
            self._pending_slots.release()
            return
        seq = self._next_enqueue_seq
        self._next_enqueue_seq += 1
        self._queue.put_nowait((seq, sentence))

    async def feed_delta(self, delta: str) -> None:
        if self._cancelled or not delta:
            return
        self._received_chunks += 1
        clean = self._filter.feed(delta)
        if not clean:
            return
        for sentence in self._chunker.feed(clean):
            if self._cancelled:
                return
            await self._enqueue_sentence(sentence)

    async def finish(self, *, after_playback_action: str = "") -> StreamingTtsSummary:
        if self._cancelled:
            await self.aclose()
            return self._summary()
        self._after_playback_action = str(after_playback_action or "")
        tail_filtered = self._filter.flush()
        pending_sentences: list[str] = []
        if tail_filtered:
            pending_sentences.extend(self._chunker.feed(tail_filtered))
        pending_sentences.extend(self._chunker.flush())
        for sentence in pending_sentences:
            if self._cancelled:
                break
            await self._enqueue_sentence(sentence)

        self._total_sentences = self._next_enqueue_seq
        self._input_finished = True
        self._result_event.set()

        if self._started and not self._cancelled:
            for _ in self._worker_tasks:
                self._queue.put_nowait(None)
            tasks = [*self._worker_tasks]
            if self._emitter_task is not None:
                tasks.append(self._emitter_task)
            try:
                await asyncio.gather(*tasks)
            except asyncio.CancelledError:
                self.cancel()
                await self.aclose()
                raise
            except Exception:
                self.cancel()
                await self.aclose()
                raise
            finally:
                if self._cancelled and not self._closed:
                    await self.aclose()

            if (
                not self._cancelled
                and self._after_playback_action
                and not self._playback_action_queued
                and self._audio_emitted > 0
                and self._on_deferred_action is not None
            ):
                if await self._on_deferred_action(self._after_playback_action):
                    self._playback_action_queued = True
        elif self._cancelled:
            await self.aclose()

        self._closed = True
        return self._summary()

    def cancel(self) -> bool:
        """Immediately cancel all pending TTS worker and emitter tasks."""
        already = self._cancelled
        self._cancelled = True
        self._cancel_event.set()
        if not already:
            self._pending_slots.release()
        self._result_event.set()
        any_live = False
        current = asyncio.current_task()
        for task in (*self._worker_tasks, self._emitter_task):
            if isinstance(task, asyncio.Task) and task is not current and not task.done():
                task.cancel()
                any_live = True
        return any_live or (not already and self._started)

    async def aclose(self) -> None:
        self.cancel()
        tasks = [
            task
            for task in (*self._worker_tasks, self._emitter_task)
            if isinstance(task, asyncio.Task) and task is not asyncio.current_task()
        ]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        dropped = list(self._results.values())
        self._results.clear()
        if dropped and self._on_drop is not None:
            for chunk in dropped:
                try:
                    res = self._on_drop(chunk)
                    if asyncio.iscoroutine(res):
                        await res
                except Exception:
                    pass
        self._closed = True

    async def _worker_loop(self) -> None:
        while not self._cancelled:
            item = await self._queue.get()
            if item is None:
                break
            seq, sentence = item
            if self._cancelled:
                break
            try:
                result = await self._synthesize_fn(sentence, seq)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                result = SynthesizedSentence(seq=seq, sentence=sentence, error=exc)
            if self._cancelled:
                if self._on_drop is not None:
                    try:
                        res = self._on_drop(result)
                        if asyncio.iscoroutine(res):
                            await res
                    except Exception:
                        pass
                break
            self._results[seq] = result
            self._result_event.set()

    async def _emit_loop(self) -> None:
        next_seq = 0
        try:
            while not self._cancelled:
                while not self._cancelled and next_seq not in self._results:
                    if self._input_finished and next_seq >= self._total_sentences:
                        return
                    self._result_event.clear()
                    if next_seq in self._results or self._cancelled or (self._input_finished and next_seq >= self._total_sentences):
                        break
                    await self._result_event.wait()
                if self._cancelled:
                    return
                result = self._results.pop(next_seq)
                is_final = bool(self._input_finished and next_seq == self._total_sentences - 1)
                action = self._after_playback_action if is_final else ""
                emitted_audio = await self._emit_fn(next_seq, result, is_final, action)
                self._pending_slots.release()
                if emitted_audio:
                    self._audio_emitted += 1
                    self._spoken_sentences.append(result.spoken_text or result.sentence)
                    if action:
                        self._playback_action_queued = True
                next_seq += 1
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._emit_error = exc
            self.cancel()
            raise

    def _summary(self) -> StreamingTtsSummary:
        return StreamingTtsSummary(
            sentences_queued=self._next_enqueue_seq,
            audio_emitted=self._audio_emitted,
            playback_action_queued=self._playback_action_queued,
            spoken_text=" ".join(self._spoken_sentences).strip(),
            cancelled=self._cancelled,
            used_direct_tts=self._filter.used_direct_tts,
        )
