"""Append-only text boundaries for native group streams, without host imports."""

from dataclasses import replace
import json

import regex

from .markdown_stream_state import (
    DEFAULT_MAX_FENCE_HOLDBACK_CHARS,
    DEFAULT_MAX_INLINE_HOLDBACK_CHARS,
    DEFAULT_MAX_TABLE_HOLDBACK_CHARS,
    has_unclosed_inline_or_table,
    holdback_exceeded,
)
from .segment_control import LLM_SEGMENT_MARKER, control_token_ranges, controlled_parts


class TextSegmentStream:
    def __init__(
        self,
        policy,
        *,
        max_inline_holdback_chars: int = DEFAULT_MAX_INLINE_HOLDBACK_CHARS,
        max_table_holdback_chars: int = DEFAULT_MAX_TABLE_HOLDBACK_CHARS,
        max_fence_holdback_chars: int = DEFAULT_MAX_FENCE_HOLDBACK_CHARS,
    ):
        self.policy, self.source, self.consumed, self.published = policy, "", 0, 0
        self._after_marker = False
        self._max_inline_holdback_chars = max(0, int(max_inline_holdback_chars))
        self._max_table_holdback_chars = max(0, int(max_table_holdback_chars))
        self._max_fence_holdback_chars = max(0, int(max_fence_holdback_chars))

    def _holdback_degraded_boundaries(self, text):
        """Fallback boundaries used ONLY when malformed unclosed Markdown exceeds holdback cap."""
        policy = self.policy
        if policy.rule_mode == "words":
            from .segmentation import _coalesce_punctuation_boundaries, _width_words, _word_boundaries
            words = tuple(json.loads(policy.split_words))
            if policy.match_width_variants:
                words = _width_words(words)
            raw = _word_boundaries(text, words, control_token_ranges(text))
            return _coalesce_punctuation_boundaries(text, tuple(end for end in raw if end > 0))
        pattern = (
            policy.rule_regex if policy.rule_mode == "regex" else
            r"(?:\r?\n[ \t]*){2,}" if policy.rule_mode == "paragraphs" else
            r"[。！？!?；;]+[”’）】]*|(?:\r?\n[ \t]*){2,}"
        )
        try:
            ends = tuple(match.end() for match in regex.finditer(pattern, text, timeout=0.05) if match.end() > 0)
        except TimeoutError:
            return ()
        from .segmentation import _coalesce_punctuation_boundaries
        return _coalesce_punctuation_boundaries(text, ends)

    def feed(self, text):
        if text and self._after_marker:
            if text.startswith("\r\n"):
                text = text[2:]
            elif text.startswith("\n"):
                text = text[1:]
            self._after_marker = False
        self.source += text
        ready = []
        while (boundary := self._boundary(self.source[self.consumed:])) is not None:
            end, explicit = boundary
            body = self.source[self.consumed:self.consumed + end]
            parts, _ = controlled_parts(body)
            body = "".join(parts)
            self.consumed += end
            if explicit:
                body = body.rstrip(" \t\r\n")
                if self.source.startswith("\r\n", self.consumed):
                    self.consumed += 2
                elif self.source.startswith("\n", self.consumed):
                    self.consumed += 1
                elif self.consumed == len(self.source):
                    self._after_marker = True
            if body.strip():
                ready.append(body)
                self.published += 1
        return tuple(ready)

    def finish(self):
        body = self.source[self.consumed:]
        if not body.strip():
            return ()
        parts, _ = controlled_parts(body)
        if not parts:
            return ()
        # Long replies retain all text even beyond the policy's bounded rule
        # input. Already published stream parts can never be retracted.
        if len(body) > 65536:
            return ("".join(parts),)
        policy = replace(self.policy, max_segments=max(1, self.policy.max_segments - self.published))
        if len(self.source) > policy.threshold:
            policy = replace(policy, threshold=1)
        return policy.parts(body)

    def _boundary(self, text):
        policy = self.policy
        if (not policy.enabled or policy.streaming_mode != "incremental"
                or self.published >= policy.max_segments - 1):
            return None
        candidates = []
        first_marker_start = None
        if policy.llm_controlled:
            parts, explicit = controlled_parts(text)
            if explicit and len(parts) > 1:
                marker = text.find(LLM_SEGMENT_MARKER, len(parts[0].rstrip()))
                if marker >= 0:
                    first_marker_start = marker
                    candidates.append((marker + len(LLM_SEGMENT_MARKER), True))
            else:
                marker_ranges = control_token_ranges(text)
                if marker_ranges:
                    tok_start, tok_end = marker_ranges[0]
                    if text[tok_start:tok_end] == LLM_SEGMENT_MARKER:
                        first_marker_start = tok_start
                        candidates.append((tok_end, True))
        if len(self.source) <= policy.threshold:
            rule_ends = policy.rule_boundaries(text)
            if not rule_ends and holdback_exceeded(
                text,
                max_inline_holdback=self._max_inline_holdback_chars,
                max_table_holdback=self._max_table_holdback_chars,
                max_fence_holdback=self._max_fence_holdback_chars,
            ):
                rule_ends = self._holdback_degraded_boundaries(text)
            for end in rule_ends:
                if sum(not char.isspace() for char in text[:end]) < policy.min_segment_chars:
                    continue
                # If an explicit LLM split marker sits right after this punctuation
                # boundary (only whitespace in between), let the marker consume
                # both the boundary and its delimiter cleanly instead of leaving a
                # stray marker + leading newline for the next bubble.
                if first_marker_start is not None and end <= first_marker_start and not text[end:first_marker_start].strip():
                    continue
                candidates.append((end, False))
        for end, explicit in sorted(set(candidates)):
            if not explicit and (end >= len(text) or not text[end:].strip()):
                continue
            if not explicit and sum(not char.isspace() for char in text[end:]) < policy.min_segment_chars:
                continue
            if not explicit and has_unclosed_inline_or_table(
                text,
                end,
                max_inline_holdback=self._max_inline_holdback_chars,
                max_table_holdback=self._max_table_holdback_chars,
                max_fence_holdback=self._max_fence_holdback_chars,
            ):
                continue
            if not explicit and policy.rule_mode == "words":
                words = json.loads(policy.split_words)
                if any(text[start:] and len(text[start:]) < len(word) and word.startswith(text[start:])
                       for word in words for start in range(max(0, end - len(word)), end)):
                    continue
                if text[end - 1] in ".…~～" and text[end] == text[end - 1]:
                    continue
            return end, explicit
        return None
