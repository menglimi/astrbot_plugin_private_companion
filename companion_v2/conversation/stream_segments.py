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
        self._saw_explicit_marker = False
        self._max_inline_holdback_chars = max(0, int(max_inline_holdback_chars))
        self._max_table_holdback_chars = max(0, int(max_table_holdback_chars))
        self._max_fence_holdback_chars = max(0, int(max_fence_holdback_chars))

    @staticmethod
    def _paragraph_boundaries(text):
        """Return double-newline paragraph boundaries outside protected Markdown constructs."""
        from .segmentation import (
            _coalesce_punctuation_boundaries,
            _merge_ranges,
            _structured_card_ranges,
            literal_ranges,
        )

        protected = _merge_ranges((
            *literal_ranges(text),
            *_structured_card_ranges(text),
        ))
        try:
            raw = [
                (match.start(), match.end())
                for match in regex.finditer(r"(?:\r?\n[ \t]*){2,}", text, timeout=0.05)
                if match.end() > 0
            ]
        except TimeoutError:
            return ()
        ends = tuple(
            end
            for _start, end in raw
            if not any(a < end <= b for a, b in protected)
        )
        return _coalesce_punctuation_boundaries(text, ends)

    def _long_paragraph_min_chars(self) -> int:
        return max(self.policy.min_segment_chars, min(max(self.policy.threshold // 2, 60), 140))

    def _split_long_paragraphs(self, body: str, limit: int) -> tuple[str, ...]:
        """Split structured multi-paragraph long replies cleanly on ``\\n\\n`` up to ``limit``."""
        from .segmentation import _balanced_groups

        if limit <= 1:
            return (body,)
        bounds = self._paragraph_boundaries(body)
        if not bounds:
            return (body,)
        min_chars = self._long_paragraph_min_chars()
        start, parts = 0, []
        for end in bounds:
            if end <= start:
                continue
            chunk = body[start:end]
            if not chunk.strip():
                start = end
                continue
            parts.append(chunk)
            start = end
        tail = body[start:]
        if tail and tail.strip():
            parts.append(tail)
        elif tail and parts:
            parts[-1] += tail
        if len(parts) <= 1:
            return (body,)
        # Merge undersized lead-in / heading paragraphs with their neighbor so we
        # never emit tiny 1-line heading shards.
        merged = []
        idx = 0
        while idx < len(parts):
            current = parts[idx]
            while (
                idx + 1 < len(parts)
                and sum(not ch.isspace() for ch in current) < min_chars
            ):
                current += parts[idx + 1]
                idx += 1
            if merged and sum(not ch.isspace() for ch in current) < min_chars:
                merged[-1] += current
            else:
                merged.append(current)
            idx += 1
        if len(merged) <= 1:
            return (body,)
        return tuple(_balanced_groups(merged, limit))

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
                self._saw_explicit_marker = True
                body = body.rstrip(" \t\r\n")
                if self.source.startswith("\r\n", self.consumed):
                    self.consumed += 2
                elif self.source.startswith("\n", self.consumed):
                    self.consumed += 1
                elif self.consumed == len(self.source):
                    self._after_marker = True
            if body.strip():
                strip_comma = getattr(self.policy, "strip_trailing_bubble_comma", True)
                strip_period = getattr(self.policy, "strip_trailing_bubble_period", False)
                if strip_comma or strip_period:
                    from .segmentation import strip_trailing_bubble_commas
                    body = strip_trailing_bubble_commas(
                        (body,), source=body, enabled=strip_comma, strip_period=strip_period
                    )[0]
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
        remaining_budget = max(1, self.policy.max_segments - self.published)
        policy = replace(
            self.policy,
            max_segments=remaining_budget,
            allow_short_lead_bubble=(self.policy.allow_short_lead_bubble and self.published == 0),
        )
        if len(self.source) > policy.threshold:
            if policy.enabled and remaining_budget > 1 and len(body) > policy.threshold:
                explicit_parts, explicit_used = controlled_parts(
                    body, split_inline=policy.enabled and policy.llm_controlled
                )
                if explicit_used and len(explicit_parts) > 1:
                    return replace(policy, threshold=1).parts(body)
                para_parts = self._split_long_paragraphs("".join(parts), remaining_budget)
                if len(para_parts) > 1:
                    strip_comma = getattr(policy, "strip_trailing_bubble_comma", True)
                    strip_period = getattr(policy, "strip_trailing_bubble_period", False)
                    if strip_comma or strip_period:
                        from .segmentation import strip_trailing_bubble_commas
                        return strip_trailing_bubble_commas(
                            para_parts,
                            source="".join(para_parts),
                            enabled=strip_comma,
                            strip_period=strip_period,
                        )
                    return para_parts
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
            if policy.llm_controlled and self._saw_explicit_marker:
                # Once the model has already used an explicit split marker, avoid
                # dicing opening headings/sentences into tiny shards mid-stream;
                # only flush at substantive paragraph breaks (or explicit markers).
                min_para = self._long_paragraph_min_chars()
                for end in self._paragraph_boundaries(text):
                    if sum(not char.isspace() for char in text[:end]) < min_para:
                        continue
                    if first_marker_start is not None and end <= first_marker_start and not text[end:first_marker_start].strip():
                        continue
                    candidates.append((end, False))
            else:
                rule_ends = policy.rule_boundaries(text)
                if not rule_ends and holdback_exceeded(
                    text,
                    max_inline_holdback=self._max_inline_holdback_chars,
                    max_table_holdback=self._max_table_holdback_chars,
                    max_fence_holdback=self._max_fence_holdback_chars,
                ):
                    rule_ends = self._holdback_degraded_boundaries(text)
                from .segmentation import (
                    _is_short_reaction_lead_candidate,
                    _is_structured_block_lead_pair,
                )
                for end in rule_ends:
                    head = text[:end]
                    tail = text[end:]
                    if sum(not char.isspace() for char in head) < policy.min_segment_chars:
                        short_lead_ok = (
                            self.published == 0
                            and (
                                (
                                    policy.allow_short_lead_bubble
                                    and _is_short_reaction_lead_candidate(
                                        head,
                                        tail,
                                        min_segment_chars=policy.min_segment_chars,
                                    )
                                )
                                or (
                                    not policy.llm_controlled
                                    and _is_structured_block_lead_pair(head, tail)
                                )
                            )
                        )
                        if not short_lead_ok:
                            continue
                    # If an explicit LLM split marker sits right after this punctuation
                    # boundary (only whitespace in between), let the marker consume
                    # both the boundary and its delimiter cleanly instead of leaving a
                    # stray marker + leading newline for the next bubble.
                    if first_marker_start is not None and end <= first_marker_start and not text[end:first_marker_start].strip():
                        continue
                    candidates.append((end, False))
        else:
            # Structured long replies (> threshold): smoothly split at safe
            # paragraph boundaries (\n\n) up to max_segments instead of dumping
            # the entire remainder into one giant monolith bubble.
            min_para = self._long_paragraph_min_chars()
            for end in self._paragraph_boundaries(text):
                if sum(not char.isspace() for char in text[:end]) < min_para:
                    continue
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
            if not explicit and policy.rule_mode == "words" and len(self.source) <= policy.threshold:
                words = json.loads(policy.split_words)
                if any(text[start:] and len(text[start:]) < len(word) and word.startswith(text[start:])
                       for word in words for start in range(max(0, end - len(word)), end)):
                    continue
                if text[end - 1] in ".…~～" and text[end] == text[end - 1]:
                    continue
            return end, explicit
        return None
