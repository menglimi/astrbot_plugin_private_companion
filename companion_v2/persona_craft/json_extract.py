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

from companion_v2.execution.sap_json_repair import (
    MAX_SAP_CANDIDATES,
    _scan_balanced_or_truncated_span,
    parse_json_dict_tolerant,
    repair_json_text,
)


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

    primary_spaces: list[str] = []
    fallback_spaces: list[str] = []
    has_think_stripped = bool(stripped_think and stripped_think != text)
    if has_think_stripped:
        for match in _FENCE_BLOCK.finditer(stripped_think):
            inner = match.group(1).strip()
            if inner:
                primary_spaces.append(inner)
        primary_spaces.append(stripped_think)
    for match in _FENCE_BLOCK.finditer(text):
        inner = match.group(1).strip()
        if inner:
            fallback_spaces.append(inner)
    fallback_spaces.append(text)

    seen_spaces: set[str] = set()
    last_error: Exception | None = None

    def _scan_strict(spaces: list[str]) -> dict | None:
        nonlocal last_error
        for space in spaces:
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
                    # Before advancing into any nested `{`, check whether the
                    # outermost span starting at `start` is a repairable JSON
                    # object (e.g. trailing comma, single quotes, or truncated
                    # closing braces) so a nested sub-dict cannot hijack it.
                    span_info = _scan_balanced_or_truncated_span(space, start, allow_truncated=True)
                    if span_info is not None:
                        repaired_text, _, _ = repair_json_text(span_info[0], allow_truncation_repair=True)
                        if repaired_text:
                            try:
                                repaired_obj = json.loads(
                                    repaired_text,
                                    object_pairs_hook=_unique_pairs,
                                    parse_constant=_reject_nonfinite,
                                )
                            except json.JSONDecodeError:
                                repaired_obj = None
                            if type(repaired_obj) is dict:
                                return repaired_obj
                    pos = start + 1
                    continue
                if type(parsed) is dict:
                    return parsed
                last_error = ValueError("response is not a JSON object")
                pos = start + 1
        return None

    sap_budget = min(max_attempts, MAX_SAP_CANDIDATES)
    if has_think_stripped:
        strict_outside = _scan_strict(primary_spaces)
        if strict_outside is not None:
            return strict_outside
        sap_outside = parse_json_dict_tolerant(
            stripped_think,
            allow_truncation_repair=True,
            reject_duplicate_keys=True,
            reject_nonfinite=True,
            max_candidates=sap_budget,
        )
        if sap_outside.ok and type(sap_outside.value) is dict:
            return sap_outside.value

    strict_any = _scan_strict(fallback_spaces)
    if strict_any is not None:
        return strict_any
    sap_result = parse_json_dict_tolerant(
        raw,
        allow_truncation_repair=True,
        reject_duplicate_keys=True,
        reject_nonfinite=True,
        max_candidates=sap_budget,
    )
    if sap_result.ok and type(sap_result.value) is dict:
        return sap_result.value
    if last_error is not None:
        raise last_error
    raise ValueError(sap_result.error or "no JSON object found")


__all__ = ["MAX_JSON_DECODE_ATTEMPTS", "extract_json_object"]
