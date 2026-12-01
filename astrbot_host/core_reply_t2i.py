"""Deferred AstrBot text-to-image (t2i) rendering for segmented and voiced core replies."""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
import time
from typing import Any

from astrbot.api import logger
from astrbot.core.message.components import At, AtAll, Image, Node, Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from .core_reply import CORE_REPLY_CONTEXT_EXTRA


T2I_SEGMENTATION_MODES = frozenset(("per_segment", "whole_reply", "off"))
DEFAULT_T2I_SEGMENTATION_MODE = "per_segment"
MIN_T2I_WORD_THRESHOLD = 50
DEFAULT_T2I_WORD_THRESHOLD = 150
_SEGMENTED_MARKED = "_companion_v2_segmented"
_PRESENTED_MARKED = "_companion_v2_text_presented"


def _longest_backtick_run(text: str) -> int:
    best = 0
    current = 0
    for ch in text:
        if ch == "`":
            current += 1
            if current > best:
                best = current
        else:
            current = 0
    return best


def _sanitize_inline_code_spans(segment: str) -> str:
    """Protect inline Markdown code spans ending in ``\\`` before a closing backtick.

    Some t2i Markdown renderers treat ``\\``` at the end of an inline code span
    (e.g. Windows directory paths such as `` `media\\images\\` ``) as an escaped
    backtick, flipping code-span parity for the rest of the paragraph and causing
    angle-bracket placeholders like ``<sha256>`` to be stripped as HTML tags.
    Wrapping such spans with padded multi-backtick delimiters (`` `` path\\ `` ``)
    separates the trailing backslash from the closing backticks while preserving
    exact CommonMark rendering.
    """
    if "`" not in segment or "\\" not in segment:
        return segment
    out: list[str] = []
    length = len(segment)
    i = 0
    while i < length:
        if segment[i] != "`":
            out.append(segment[i])
            i += 1
            continue
        # Count consecutive backslashes immediately preceding the opening tick.
        bs = 0
        k = i - 1
        while k >= 0 and segment[k] == "\\":
            bs += 1
            k -= 1
        j = i
        while j < length and segment[j] == "`":
            j += 1
        run_len = j - i
        if bs % 2 == 1:
            out.append(segment[i:j])
            i = j
            continue
        # Find the matching closing run of exact length `run_len` within the paragraph.
        scan = j
        close_start = -1
        close_end = -1
        while scan < length:
            if segment[scan] == "\n":
                nxt = scan + 1
                if nxt < length and segment[nxt] == "\r":
                    nxt += 1
                if nxt < length and segment[nxt] == "\n":
                    break
                scan += 1
                continue
            if segment[scan] == "`":
                end = scan
                while end < length and segment[end] == "`":
                    end += 1
                if end - scan == run_len:
                    close_start = scan
                    close_end = end
                    break
                scan = end
                continue
            scan += 1
        if close_start < 0:
            out.append(segment[i:j])
            i = j
            continue
        inner = segment[j:close_start]
        if inner.endswith("\\"):
            delim_len = max(2, run_len, _longest_backtick_run(inner) + 1)
            delim = "`" * delim_len
            out.append(f"{delim} {inner} {delim}")
        else:
            out.append(segment[i:close_end])
        i = close_end
    return "".join(out)


def sanitize_markdown_for_t2i(text: str) -> str:
    """Safely normalize Windows-path inline code spans before Markdown t2i rendering.

    Fenced code blocks (`` ``` `` / ``~~~``) are left untouched; outside fences,
    inline code spans ending with a trailing backslash immediately before their
    closing backtick are padded inside multi-backtick delimiters.
    """
    if not isinstance(text, str) or "`" not in text or "\\" not in text:
        return text
    lines = text.splitlines(keepends=True)
    result: list[str] = []
    plain_buf: list[str] = []
    fence_char = ""
    fence_len = 0

    def flush_plain() -> None:
        if plain_buf:
            result.append(_sanitize_inline_code_spans("".join(plain_buf)))
            plain_buf.clear()

    for line in lines:
        stripped_eol = line.rstrip("\r\n")
        leading = len(stripped_eol) - len(stripped_eol.lstrip(" "))
        rest = stripped_eol[leading:] if leading <= 3 else ""
        if not fence_char:
            if rest.startswith("```") or rest.startswith("~~~"):
                ch = rest[0]
                count = 0
                while count < len(rest) and rest[count] == ch:
                    count += 1
                # CommonMark: info string on backtick fences may not contain backticks.
                if count >= 3 and (ch != "`" or "`" not in rest[count:]):
                    flush_plain()
                    fence_char = ch
                    fence_len = count
                    result.append(line)
                    continue
            plain_buf.append(line)
        else:
            result.append(line)
            if rest.startswith(fence_char * fence_len):
                after = rest.lstrip(fence_char)
                if not after.strip():
                    fence_char = ""
                    fence_len = 0
    flush_plain()
    return "".join(result)


def resolve_t2i_segmentation_mode(prepared: Any) -> str:
    """Resolve the configured deferred T2I mode for segmented/voiced replies."""
    if not isinstance(prepared, Mapping):
        return DEFAULT_T2I_SEGMENTATION_MODE
    candidate = prepared.get("t2i_segmentation_mode")
    if candidate not in T2I_SEGMENTATION_MODES:
        seg = prepared.get("segmentation_settings")
        if isinstance(seg, Mapping):
            candidate = seg.get("t2i_segmentation_mode")
    return candidate if candidate in T2I_SEGMENTATION_MODES else DEFAULT_T2I_SEGMENTATION_MODE


def _parse_threshold(config: Mapping | None) -> int:
    raw = config.get("t2i_word_threshold", DEFAULT_T2I_WORD_THRESHOLD) if isinstance(config, Mapping) else DEFAULT_T2I_WORD_THRESHOLD
    try:
        return max(int(raw), MIN_T2I_WORD_THRESHOLD)
    except (TypeError, ValueError):
        return DEFAULT_T2I_WORD_THRESHOLD


def _event_ref(core: Mapping | None) -> str:
    prepared = core.get("prepared") if isinstance(core, Mapping) else None
    if isinstance(prepared, Mapping):
        value = prepared.get("event_ref")
        if isinstance(value, str) and value:
            return value
    return "unknown"


def capture_deferred_core_t2i(event: Any, result: Any, *, astrbot_config: Mapping | None = None) -> dict[str, Any] | None:
    """Capture host T2I intent before suppressing early ResultDecorateStage rendering."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    if not isinstance(core, dict):
        return None
    explicit_flag = getattr(result, "use_t2i_", None)
    if explicit_flag is False:
        core.pop("_deferred_t2i", None)
        return None
    config_t2i = bool(astrbot_config.get("t2i")) if isinstance(astrbot_config, Mapping) else False
    if explicit_flag is not True and not config_t2i:
        core.pop("_deferred_t2i", None)
        return None
    mode = resolve_t2i_segmentation_mode(core.get("prepared"))
    threshold = _parse_threshold(astrbot_config)
    intent = {
        "enabled": True,
        "explicit": explicit_flag is True,
        "word_threshold": threshold,
        "use_network": bool(isinstance(astrbot_config, Mapping) and astrbot_config.get("t2i_strategy") == "remote"),
        "template_name": astrbot_config.get("t2i_active_template") if isinstance(astrbot_config, Mapping) else None,
        "endpoint": (astrbot_config.get("t2i_endpoint") or None) if isinstance(astrbot_config, Mapping) else None,
        "use_file_service": bool(isinstance(astrbot_config, Mapping) and astrbot_config.get("t2i_use_file_service")),
        "callback_api_base": (astrbot_config.get("callback_api_base") or "") if isinstance(astrbot_config, Mapping) else "",
        "mode": mode,
    }
    core["_deferred_t2i"] = intent
    logger.debug(
        "[CompanionV2][t2i] stage=capture event_ref=%s mode=%s threshold=%d explicit=%s",
        _event_ref(core),
        mode,
        threshold,
        intent["explicit"],
    )
    return intent


def _plain_text_from_chain(chain: Any) -> str:
    if not isinstance(chain, (list, tuple)):
        return ""
    return "".join(part.text for part in chain if isinstance(part, Plain) and isinstance(part.text, str))


def should_collapse_segments_for_t2i(event: Any, parts: Any) -> bool:
    """True when whole_reply T2I mode should merge segments into one long image."""
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    intent = core.get("_deferred_t2i") if isinstance(core, dict) else None
    if not isinstance(intent, Mapping) or not intent.get("enabled"):
        return False
    if intent.get("mode") != "whole_reply" or core.get("_native_voice_response"):
        return False
    prepared = core.get("prepared")
    voice_policy = prepared.get("voice_reply_policy") if isinstance(prepared, Mapping) else None
    if (
        voice_policy is not None
        and getattr(voice_policy, "delivery_mode", None) == "voice_only"
        and getattr(voice_policy, "trigger_mode", None) != "never"
        and (
            bool(core.get("_voice_authored"))
            or not getattr(voice_policy, "uses_model_tags", True)
        )
    ):
        return False
    if not isinstance(parts, (list, tuple)) or len(parts) <= 1:
        return False
    texts = []
    for part in parts:
        chain = getattr(part, "chain", None)
        if isinstance(chain, (list, tuple)) and any(isinstance(comp, Node) for comp in chain):
            return False
        text = _plain_text_from_chain(chain).strip()
        if text:
            texts.append(text)
    if not texts:
        return False
    combined = "\n\n".join(texts)
    return len(combined) > int(intent.get("word_threshold", DEFAULT_T2I_WORD_THRESHOLD))


def collapse_segments_for_t2i(message: Any, parts: Any) -> Any:
    """Merge multi-segment parts into a single chain while preserving headers, markers, and voice source."""
    merged_texts: list[str] = []
    leading_headers: list[Any] = []
    trailing_non_plain: list[Any] = []
    voice_sources: list[str] = []
    seen_plain = False
    segmented_mark = False
    presented_mark = None
    for part in parts:
        if getattr(part, _SEGMENTED_MARKED, False):
            segmented_mark = True
        if presented_mark is None:
            candidate_presented = getattr(part, _PRESENTED_MARKED, None)
            if candidate_presented is not None:
                presented_mark = candidate_presented
        chain = getattr(part, "chain", None)
        if isinstance(chain, (list, tuple)):
            part_text = _plain_text_from_chain(chain).strip()
            if part_text:
                merged_texts.append(part_text)
            for comp in chain:
                if isinstance(comp, Plain):
                    if isinstance(comp.text, str) and comp.text.strip():
                        seen_plain = True
                    continue
                if isinstance(comp, Reply) or (not seen_plain and isinstance(comp, (At, AtAll))):
                    leading_headers.append(comp)
                else:
                    trailing_non_plain.append(comp)
        source = getattr(part, "_companion_v2_voice_source", None)
        if isinstance(source, str) and source.strip():
            voice_sources.append(source.strip())
    replies = [comp for comp in leading_headers if isinstance(comp, Reply)]
    other_headers = [comp for comp in leading_headers if not isinstance(comp, Reply)]
    chain_items: list[Any] = [*replies, *other_headers]
    if merged_texts:
        chain_items.append(Plain("\n\n".join(merged_texts)))
    chain_items.extend(trailing_non_plain)
    derive = getattr(message, "derive", None)
    collapsed = derive(chain_items) if callable(derive) else MessageChain(chain=chain_items)
    if segmented_mark:
        setattr(collapsed, _SEGMENTED_MARKED, True)
    if presented_mark is not None:
        setattr(collapsed, _PRESENTED_MARKED, presented_mark)
    if hasattr(collapsed, "chain"):
        if voice_sources:
            object.__setattr__(collapsed, "_companion_v2_voice_source", "\n".join(voice_sources))
        elif merged_texts:
            raw_original = _plain_text_from_chain(getattr(message, "chain", None)).strip()
            fallback_source = (
                raw_original
                if raw_original and all(text in raw_original for text in merged_texts)
                else "\n".join(merged_texts)
            )
            object.__setattr__(collapsed, "_companion_v2_voice_source", fallback_source)
    return collapsed


def _derive(message: Any, chain: list[Any]) -> Any:
    derive = getattr(message, "derive", None)
    derived = derive(chain) if callable(derive) else MessageChain(chain=chain)
    if getattr(message, _SEGMENTED_MARKED, False):
        setattr(derived, _SEGMENTED_MARKED, True)
    presented = getattr(message, _PRESENTED_MARKED, None)
    if presented is not None:
        setattr(derived, _PRESENTED_MARKED, presented)
    return derived


async def apply_deferred_core_t2i(event: Any, part: Any) -> Any:
    """Render eligible long Plain text into an Image using AstrBot's HtmlRenderer.

    The caller keeps the original ``part`` for history, memory, and idempotency
    deduplication, and only sends the returned rendered message on the wire.
    """
    core = event.get_extra(CORE_REPLY_CONTEXT_EXTRA)
    intent = core.get("_deferred_t2i") if isinstance(core, dict) else None
    if not isinstance(intent, Mapping) or not intent.get("enabled"):
        return part
    ref = _event_ref(core)
    mode = str(intent.get("mode") or DEFAULT_T2I_SEGMENTATION_MODE)
    if mode == "off":
        logger.debug("[CompanionV2][t2i] stage=skip event_ref=%s mode=off reason=mode_off", ref)
        return part
    if isinstance(core, dict) and core.get("_native_voice_response"):
        logger.debug("[CompanionV2][t2i] stage=skip event_ref=%s mode=%s reason=native_tts", ref, mode)
        return part

    chain = getattr(part, "chain", None)
    if not isinstance(chain, (list, tuple)) or not chain:
        return part
    if any(isinstance(comp, Node) for comp in chain):
        return part

    plain_parts = [comp.text for comp in chain if isinstance(comp, Plain) and isinstance(comp.text, str)]
    if not plain_parts:
        # voice_only success hides Plain text; standalone Record/Image parts carry no text.
        return part
    plain_text = "".join(plain_parts)
    if not plain_text.strip():
        return part

    threshold = int(intent.get("word_threshold", DEFAULT_T2I_WORD_THRESHOLD))
    if len(plain_text) <= threshold:
        logger.debug(
            "[CompanionV2][t2i] stage=skip event_ref=%s mode=%s reason=below_threshold chars=%d threshold=%d",
            ref,
            mode,
            len(plain_text),
            threshold,
        )
        return part

    from astrbot.core import file_token_service, html_renderer

    render_text = sanitize_markdown_for_t2i(plain_text)
    started = time.monotonic()
    try:
        url = await html_renderer.render_t2i(
            render_text,
            return_url=True,
            use_network=bool(intent.get("use_network")),
            template_name=intent.get("template_name"),
            endpoint=intent.get("endpoint") or None,
        )
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.warning(
            "[CompanionV2][t2i] stage=render event_ref=%s mode=%s state=fallback_text chars=%d threshold=%d error_type=%s",
            ref,
            mode,
            len(plain_text),
            threshold,
            type(error).__name__,
        )
        return part

    elapsed_ms = round((time.monotonic() - started) * 1000)
    if elapsed_ms > 3000:
        logger.warning(
            "[CompanionV2][t2i] stage=render event_ref=%s mode=%s state=slow ms=%d chars=%d",
            ref,
            mode,
            elapsed_ms,
            len(plain_text),
        )
    if not isinstance(url, str) or not url:
        logger.warning(
            "[CompanionV2][t2i] stage=render event_ref=%s mode=%s state=fallback_text reason=empty_url chars=%d",
            ref,
            mode,
            len(plain_text),
        )
        return part

    try:
        if url.startswith("http"):
            image = Image.fromURL(url)
        elif intent.get("use_file_service") and intent.get("callback_api_base"):
            token = await file_token_service.register_file(url)
            image = Image.fromURL(f"{intent['callback_api_base']}/api/file/{token}")
        else:
            image = Image.fromFileSystem(url)
        try:
            object.__setattr__(image, "_companion_v2_t2i_card", True)
        except Exception:
            pass
    except asyncio.CancelledError:
        raise
    except Exception as error:
        logger.warning(
            "[CompanionV2][t2i] stage=render event_ref=%s mode=%s state=fallback_text reason=image_wrap_failed error_type=%s",
            ref,
            mode,
            type(error).__name__,
        )
        return part

    output: list[Any] = []
    inserted = False
    for comp in chain:
        if isinstance(comp, Plain):
            if not inserted:
                output.append(image)
                inserted = True
        else:
            output.append(comp)
    logger.info(
        "[CompanionV2][t2i] stage=render event_ref=%s mode=%s state=rendered chars=%d threshold=%d ms=%d",
        ref,
        mode,
        len(plain_text),
        threshold,
        elapsed_ms,
    )
    return _derive(part, output)
