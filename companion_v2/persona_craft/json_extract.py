"""Shared bounded JSON object extraction using ``json.JSONDecoder.raw_decode``.

Replaces fragile ``text.find("{") .. text.rfind("}")`` slicing across the
persona workshop, persona designer, role-profile drafts, and relationship
profile drafts so reasoning blocks (``<think>...</think>``), prose chatter with
braces (``{称呼}``, ``{{split_marker}}``), and markdown fences never break JSON
decoding, while still rejecting duplicate keys, non-finite constants, and
unauthorized outermost objects.
"""

from __future__ import annotations

import json
import re


MAX_JSON_DECODE_ATTEMPTS = 256
_FENCE_BLOCK = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_THINK_BLOCK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate result key")
        result[key] = value
    return result


def _reject_nonfinite(_token):
    raise ValueError("invalid number")


def extract_json_object(raw: str, *, max_attempts: int = MAX_JSON_DECODE_ATTEMPTS) -> dict:
    """Extract and validate one JSON object from model text via ``raw_decode``.

    Search order:
    1. Markdown fenced blocks outside ``<think>...</think>`` (if any);
    2. Remaining markdown fenced blocks in the raw text;
    3. Full text with ``<think>...</think>`` removed (if present);
    4. Full raw text.

    Inside each search space, scans ``{`` positions left-to-right with
    ``JSONDecoder.raw_decode`` and returns the first valid JSON ``dict``.
    Because it returns the first outermost valid object, an unauthorized outer
    wrapper (e.g. ``{"apply": true, "nested": {...}}``) is returned to the
    caller for rejection rather than skipped.
    """
    if type(raw) is not str or not raw.strip():
        raise ValueError("model result is empty")
    if type(max_attempts) is not int or max_attempts < 1:
        raise ValueError("max_attempts must be a positive integer")

    decoder = json.JSONDecoder(object_pairs_hook=_unique_pairs, parse_constant=_reject_nonfinite)
    text = raw.strip()
    stripped_think = _THINK_BLOCK.sub("\n", text).strip()

    search_spaces: list[str] = []
    if stripped_think and stripped_think != text:
        for match in _FENCE_BLOCK.finditer(stripped_think):
            inner = match.group(1).strip()
            if inner:
                search_spaces.append(inner)
    for match in _FENCE_BLOCK.finditer(text):
        inner = match.group(1).strip()
        if inner:
            search_spaces.append(inner)
    if stripped_think and stripped_think != text:
        search_spaces.append(stripped_think)
    search_spaces.append(text)

    seen_spaces: set[str] = set()
    last_error: Exception | None = None
    for space in search_spaces:
        if space in seen_spaces:
            continue
        seen_spaces.add(space)
        pos = 0
        attempts = 0
        while attempts < max_attempts:
            start = space.find("{", pos)
            if start < 0:
                break
            attempts += 1
            try:
                parsed, _end = decoder.raw_decode(space, start)
            except json.JSONDecodeError as error:
                last_error = error
                pos = start + 1
                continue
            if type(parsed) is dict:
                return parsed
            last_error = ValueError("response is not a JSON object")
            pos = start + 1
    if last_error is not None:
        raise last_error
    raise ValueError("no JSON object found")


__all__ = ["MAX_JSON_DECODE_ATTEMPTS", "extract_json_object"]
