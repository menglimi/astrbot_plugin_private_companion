"""Grapheme-safe, prompt-injection-resistant display name & nickname sanitization.

Pure domain module (zero host / AstrBot imports). Normalizes platform nicknames,
group cards, and role/user titles so arbitrarily long or decorative Unicode
nicknames never break prompt envelopes, Markdown fences, BiDi rendering, or
multi-codepoint emoji clusters.
"""

from __future__ import annotations

import re

try:
    import regex as _grapheme_re
except ImportError:  # pragma: no cover - regex is a declared runtime dependency
    _grapheme_re = None


# ASCII C0/C1 control characters and Unicode BiDi override/isolate controls that
# can spoof text direction or split structured prompt lines.
_CONTROL_AND_BIDI_RE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]"
)
_LINE_BREAK_RE = re.compile(r"[\r\n\t\u2028\u2029]+")
_CODE_FENCE_RE = re.compile(r"`{3,}")
_MULTI_SPACE_RE = re.compile(r"[ \u00a0]{2,}")


def truncate_graphemes(text: str, max_graphemes: int) -> str:
    """Truncate ``text`` to at most ``max_graphemes`` extended grapheme clusters."""
    if not text or max_graphemes <= 0:
        return ""
    if _grapheme_re is not None:
        clusters = _grapheme_re.findall(r"\X", text)
        if len(clusters) <= max_graphemes:
            return text
        return "".join(clusters[:max_graphemes]).strip()
    return text[:max_graphemes].strip()


def sanitize_display_name(value, *, max_graphemes: int = 64) -> str:
    """Return a single-line, BiDi-safe, grapheme-bounded display name."""
    if not isinstance(value, str):
        return ""
    cleaned = _CONTROL_AND_BIDI_RE.sub("", value)
    cleaned = _LINE_BREAK_RE.sub(" ", cleaned)
    cleaned = _CODE_FENCE_RE.sub("'", cleaned)
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        return ""
    # Neutralize leading Markdown heading/blockquote syntax that could hijack
    # bulleted prompt lines while keeping normal punctuation and emoji intact.
    cleaned = re.sub(r"^(?:[#>]+\s*)+", "", cleaned).strip()
    if not cleaned:
        return ""
    return truncate_graphemes(cleaned, max_graphemes)


__all__ = ["sanitize_display_name", "truncate_graphemes"]
