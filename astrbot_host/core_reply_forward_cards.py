"""Protocol-resilient QQ forward card decoding, bare-image lookup, and safe materialization.

Pure helper module backing :mod:`astrbot_host.core_reply_forwards`:
- Safe XXE-immune XML (``serviceID="35"`` / ``viewMultiMsg``) and JSON
  (``com.tencent.multimsg`` + general ARK) card decoders with lossless preview
  fallback when nested piggyback payloads lack fetchable ``resid``.
- Top-level forward discovery covering ``Forward`` / ``Node`` / ``Nodes``,
  top-level ``Json(com.tencent.multimsg)``, ``Xml(viewMultiMsg)``, and vanilla
  AstrBot ``Unknown`` downgrades backed by ``raw_message["message"]``.
- Linear-time CQ tag scanner supporting ``[CQ:forward,...]``, ``[CQ:json,...]``,
  ``[CQ:xml,...]``, ``[CQ:image,...]``, and ``[CQ:mface,...]``.
- Bounded ``get_image`` resolution for bare filenames / MD5s (with ``self_id``
  routing) and SSRF-safe temporary local materialization tracked via
  ``event.track_temporary_local_file``.
"""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
import hashlib
import html
import json
import logging
from pathlib import Path
import re
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4
import xml.etree.ElementTree as ET

from companion_v2.conversation.media.models import MAX_IMAGE_BYTES


logger = logging.getLogger(__name__)

FORWARD_EXTRACTOR_CAPABILITY = "nested_xml_json_v2"
MATERIALIZED_FORWARD_IMAGES_EXTRA = "_companion_forward_materialized_images"
FORWARD_IMAGE_TEMP_SUBDIR = "companion_forward_images"

MAX_HTTP_IMAGE_URL_CHARS = 2048
MAX_INLINE_IMAGE_DATA_CHARS = 2 * 1024 * 1024
DEFAULT_IMAGE_MATERIALIZE_TIMEOUT_SECONDS = 8.0
MAX_CARD_XML_CHARS = 131072
MAX_CARD_JSON_CHARS = 131072
MAX_PREVIEW_LINES = 12

TOP_LEVEL_FORWARD_KINDS = frozenset({"Forward", "Node", "Nodes"})
_FORWARD_ID_KEYS = ("id", "message_id", "resid", "res_id", "resId", "forward_id")
_MULTIMSG_XML_ID_ATTRS = ("m_resid", "resid", "resId", "res_id", "m_fileName", "fileName", "filename")
_DATA_IMAGE_BASE64_RE = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\r\n]+$")
_BASE64_SCHEME_RE = re.compile(r"^base64://[A-Za-z0-9+/=\r\n]+$")
_BARE_IMAGE_REF_RE = re.compile(
    r"^(?:\{?[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}\}?"
    r"(?:\.[a-zA-Z0-9]{1,8})?"
    r"|[A-Za-z0-9_-][A-Za-z0-9._-]{1,200}\.(?:png|jpe?g|gif|webp|bmp|heic|avif))$",
    re.IGNORECASE,
)
_IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".avif"})
_MIME_EXTENSIONS = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_XML_DANGEROUS_DECL_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_XML_STRAY_AMP_RE = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")
_XML_MSG_TAG_RE = re.compile(r"<msg\b([^>]*)>", re.IGNORECASE | re.DOTALL)
_XML_ATTR_RE = re.compile(r'([A-Za-z_][A-Za-z0-9_:-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_XML_TITLE_TAG_RE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_XML_SUMMARY_TAG_RE = re.compile(r"<summary\b[^>]*>(.*?)</summary>", re.IGNORECASE | re.DOTALL)
_XML_SOURCE_TAG_RE = re.compile(r"<source\b([^>]*)(?:/>|>(.*?)</source>)", re.IGNORECASE | re.DOTALL)
_XML_STRIP_TAGS_RE = re.compile(r"<[^>]+>")
_CQ_TYPE_RE = re.compile(r"[a-zA-Z0-9_-]+")


@dataclass(frozen=True)
class ForwardCardSpec:
    """Normalized top-level or nested QQ forward reference."""

    kind: str  # "forward" | "node" | "nodes" | "json_multimsg" | "xml_multimsg"
    forward_ids: tuple[str, ...] = ()
    inline_nodes: list[Any] | None = None
    fallback_preview: str = ""
    preview_lines: tuple[str, ...] = ()
    source_label: str = ""
    component: Any = None
    component_index: int | None = None


@dataclass(frozen=True)
class CardParseResult:
    """Result of parsing one QQ JSON/XML card payload."""

    is_multimsg: bool
    rendered_text: str
    forward_spec: ForwardCardSpec | None = None


def component_kind(part: Any) -> str:
    """Return a normalized AstrBot component type name without hard SDK imports."""
    raw = getattr(part, "type", None)
    kind = getattr(raw, "value", getattr(raw, "name", raw))
    if isinstance(kind, str) and kind:
        return kind
    return type(part).__name__


def message_components(event: Any) -> tuple[Any, ...]:
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "message", None)
    if isinstance(raw, (list, tuple)):
        return tuple(raw)
    try:
        return tuple(raw) if raw is not None else ()
    except TypeError:
        return ()


def raw_message_segments(event: Any) -> tuple[Mapping[str, Any], ...]:
    """Return top-level raw OneBot dict segments from ``event.message_obj.raw_message``."""
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "raw_message", None)
    if not isinstance(raw, Mapping):
        return ()
    original = raw.get("message")
    if isinstance(original, list):
        return tuple(seg for seg in original if isinstance(seg, Mapping))
    return ()


def raw_message_cq_string(event: Any) -> str:
    """Return top-level raw CQ string when ``raw_message['message']`` is a string."""
    message_obj = getattr(event, "message_obj", None)
    raw = getattr(message_obj, "raw_message", None)
    if not isinstance(raw, Mapping):
        return ""
    original = raw.get("message")
    if isinstance(original, str) and "[CQ:" in original:
        return original
    raw_text = raw.get("raw_message")
    if isinstance(raw_text, str) and "[CQ:" in raw_text:
        return raw_text
    return ""


def sanitize_inline(value: Any, limit: int = 80) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.replace("\x00", "").split()).strip()
    if len(cleaned) > limit:
        return cleaned[: max(1, limit - 1)].rstrip() + "…"
    return cleaned


def cq_unescape(text: str) -> str:
    return (
        html.unescape(text)
        .replace("&#44;", ",")
        .replace("&#91;", "[")
        .replace("&#93;", "]")
    )


def parse_cq_params(param_str: str) -> dict[str, str]:
    params: dict[str, str] = {}
    if not param_str:
        return params
    stripped = param_str.lstrip(",")
    if stripped.startswith("data="):
        body = stripped[5:]
        lead = body.lstrip()
        if lead.startswith("{"):
            # Preserve unescaped commas inside JSON while still parsing trailing ,key=val params.
            depth = 0
            in_str = False
            escaped = False
            end_pos = -1
            for idx, ch in enumerate(body):
                if in_str:
                    if escaped:
                        escaped = False
                    elif ch == "\\":
                        escaped = True
                    elif ch == '"':
                        in_str = False
                else:
                    if ch == '"':
                        in_str = True
                    elif ch == "{":
                        depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            end_pos = idx + 1
                            break
            if end_pos > 0:
                params["data"] = cq_unescape(body[:end_pos])
                rest = body[end_pos:].lstrip()
                if rest.startswith(","):
                    for chunk in rest[1:].split(","):
                        if chunk and "=" in chunk:
                            k, v = chunk.split("=", 1)
                            params[k.strip()] = cq_unescape(v)
                return params
        elif lead.startswith(("<", "&lt;", "&#60;")):
            close_idx = body.find("</msg>")
            if close_idx >= 0:
                end_pos = close_idx + 6
                params["data"] = cq_unescape(body[:end_pos])
                rest = body[end_pos:].lstrip()
                if rest.startswith(","):
                    for chunk in rest[1:].split(","):
                        if chunk and "=" in chunk:
                            k, v = chunk.split("=", 1)
                            params[k.strip()] = cq_unescape(v)
                return params
    for chunk in param_str.split(","):
        if not chunk or "=" not in chunk:
            continue
        key, val = chunk.split("=", 1)
        params[key.strip()] = cq_unescape(val)
    return params


def iter_cq_tags(raw_text: str) -> Iterator[tuple[int, int, str, str]]:
    """Linear-time CQ tag scanner yielding ``(start, end, cq_type, param_str)``.

    Handles standard CQ-escaped payloads as well as unescaped JSON arrays
    (``[CQ:json,data={"news":[...]}]``) and XML payloads without catastrophic
    regex backtracking.
    """
    n = len(raw_text)
    cursor = 0
    while cursor < n:
        start = raw_text.find("[CQ:", cursor)
        if start < 0:
            break
        type_start = start + 4
        m_type = _CQ_TYPE_RE.match(raw_text, type_start)
        if m_type is None:
            cursor = type_start
            continue
        cq_type = m_type.group(0).lower()
        after_type = m_type.end()
        if after_type >= n:
            break
        ch = raw_text[after_type]
        if ch == "]":
            yield start, after_type + 1, cq_type, ""
            cursor = after_type + 1
            continue
        if ch != ",":
            cursor = after_type
            continue

        # Standard close position (used for non-json/xml or fallback).
        simple_end = raw_text.find("]", after_type + 1)
        if simple_end < 0:
            break

        end = simple_end
        if cq_type == "json":
            # Scan balanced JSON object if unescaped brackets appear inside data={...}.
            idx = after_type + 1
            if raw_text.startswith("data=", idx):
                j = idx + 5
                while j < n and raw_text[j].isspace():
                    j += 1
                if j < n and raw_text[j] == "{":
                    depth = 0
                    in_str = False
                    escaped = False
                    k = j
                    while k < n:
                        c = raw_text[k]
                        if in_str:
                            if escaped:
                                escaped = False
                            elif c == "\\":
                                escaped = True
                            elif c == '"':
                                in_str = False
                        else:
                            if c == '"':
                                in_str = True
                            elif c == "{":
                                depth += 1
                            elif c == "}":
                                depth -= 1
                                if depth == 0:
                                    close_bracket = raw_text.find("]", k + 1)
                                    if close_bracket >= 0:
                                        end = close_bracket
                                    break
                        k += 1
        elif cq_type == "xml":
            close_msg = raw_text.find("</msg>", after_type + 1)
            if close_msg >= 0:
                close_bracket = raw_text.find("]", close_msg + 6)
                if close_bracket >= 0:
                    end = close_bracket

        yield start, end + 1, cq_type, raw_text[after_type:end]
        cursor = end + 1


def normalize_image_ref(value: Any) -> str:
    """Allow only safe remote HTTP(S) URLs or bounded inline base64 image refs.

    Strictly rejects local filesystem paths, ``file://`` URIs, bare filenames,
    and non-image schemes so untrusted third-party forward nodes can never
    trigger arbitrary local file reads or waste image budget.
    """
    if not isinstance(value, str):
        return ""
    cleaned = value.strip()
    if not cleaned:
        return ""
    lower = cleaned.lower()
    if lower.startswith(("http://", "https://")):
        if len(cleaned) > MAX_HTTP_IMAGE_URL_CHARS or any(ord(ch) < 32 or ch.isspace() for ch in cleaned):
            return ""
        try:
            parsed = urlsplit(cleaned)
        except ValueError:
            return ""
        if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
            return cleaned
        return ""
    if lower.startswith("base64://"):
        compact = "".join(cleaned.split())
        if len(compact) <= MAX_INLINE_IMAGE_DATA_CHARS and _BASE64_SCHEME_RE.match(compact):
            return compact
        return ""
    if lower.startswith("data:image/"):
        compact = "".join(cleaned.split())
        if len(compact) <= MAX_INLINE_IMAGE_DATA_CHARS and _DATA_IMAGE_BASE64_RE.match(compact):
            return compact
        return ""
    return ""


def pick_safe_image_ref(*candidates: Any) -> str:
    for candidate in candidates:
        normalized = normalize_image_ref(candidate)
        if normalized:
            return normalized
    return ""


def extract_bare_image_candidate(*candidates: Any) -> str:
    """Return a strictly safe bare OneBot image filename / MD5 suitable for ``get_image``.

    Rejects URLs, schemes, path separators, parent traversal, whitespace, and
    arbitrary local paths.
    """
    for candidate in candidates:
        if not isinstance(candidate, str):
            continue
        cleaned = candidate.strip()
        if (
            not cleaned
            or len(cleaned) > 256
            or "/" in cleaned
            or "\\" in cleaned
            or ":" in cleaned
            or ".." in cleaned
            or any(ord(ch) < 32 or ch.isspace() for ch in cleaned)
        ):
            continue
        if _BARE_IMAGE_REF_RE.fullmatch(cleaned):
            return cleaned
    return ""


def _clean_id(value: Any) -> str:
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned and len(cleaned) <= 512 and not any(ord(ch) < 32 for ch in cleaned):
            return cleaned
    return ""


def _dedupe_ids(*values: Any) -> tuple[str, ...]:
    out: list[str] = []
    seen: set[str] = set()
    for val in values:
        cid = _clean_id(val)
        if cid and cid not in seen:
            seen.add(cid)
            out.append(cid)
    return tuple(out)


def extract_forward_candidate_ids(obj: Any) -> tuple[str, ...]:
    """Extract ordered candidate forward IDs from a dict segment or AstrBot component."""
    if isinstance(obj, Mapping):
        data = obj.get("data") if isinstance(obj.get("data"), Mapping) else obj
        vals: list[Any] = []
        for key in _FORWARD_ID_KEYS:
            if key in data:
                vals.append(data.get(key))
            if data is not obj and key in obj:
                vals.append(obj.get(key))
        return _dedupe_ids(*vals)
    vals = [getattr(obj, key, None) for key in _FORWARD_ID_KEYS]
    return _dedupe_ids(*vals)


def node_inline_children(part: Any) -> list[Any] | None:
    if isinstance(part, Mapping):
        data = part.get("data") if isinstance(part.get("data"), Mapping) else part
        for key in ("content", "nodes", "messages"):
            val = data.get(key)
            if isinstance(val, list) and val:
                return val
        if data is not part:
            for key in ("content", "nodes", "messages"):
                val = part.get(key)
                if isinstance(val, list) and val:
                    return val
        return None
    for attr in ("nodes", "content", "messages"):
        val = getattr(part, attr, None)
        if isinstance(val, list) and val:
            return val
    return None


def resolve_routing_self_id(event: Any) -> int | str | None:
    """Resolve OneBot ``self_id`` routing parameter from ``event`` if present."""
    message_obj = getattr(event, "message_obj", None)
    candidates: list[Any] = [getattr(message_obj, "self_id", None)]
    raw_msg = getattr(message_obj, "raw_message", None)
    if isinstance(raw_msg, Mapping):
        candidates.append(raw_msg.get("self_id"))
    getter = getattr(event, "get_self_id", None)
    if callable(getter):
        try:
            candidates.append(getter())
        except Exception:
            pass
    for raw in candidates:
        if isinstance(raw, bool) or raw is None:
            continue
        if isinstance(raw, int):
            if raw > 0:
                return raw
            continue
        if isinstance(raw, str):
            stripped = raw.strip()
            if stripped and stripped != "0":
                return stripped
    return None


def _format_nested_preview(
    *,
    source: str,
    preview_lines: list[str],
    summary: str,
    brief: str = "",
) -> str:
    sections: list[str] = []
    if source:
        sections.append(source)
    if preview_lines:
        sections.append(" / ".join(preview_lines))
    if summary and summary != source and summary not in preview_lines:
        sections.append(summary)
    if not sections and brief:
        sections.append(brief)
    if not sections:
        return "[嵌套聊天记录（无可读摘要）]"
    return f"[嵌套聊天记录（卡片摘要）: {' | '.join(sections)}]"


def _dedupe_preserve(items: list[str], *, limit: int = MAX_PREVIEW_LINES) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
            if len(out) >= limit:
                break
    return out


def _parse_json_object(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, Mapping):
        return dict(raw)
    if not isinstance(raw, str):
        return None
    text = raw.strip()
    if not text or len(text) > MAX_CARD_JSON_CHARS:
        return None
    for candidate in (text, cq_unescape(text)):
        if not candidate or not candidate.lstrip().startswith("{"):
            continue
        try:
            parsed = json.loads(candidate)
        except Exception:
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def parse_card_json(raw: Any) -> CardParseResult:
    """Decode QQ ``com.tencent.multimsg`` forward cards and ordinary ARK JSON cards."""
    parsed = _parse_json_object(raw)
    if parsed is None:
        return CardParseResult(is_multimsg=False, rendered_text="")

    app_name = str(parsed.get("app") or "").strip().lower()
    meta = parsed.get("meta") if isinstance(parsed.get("meta"), Mapping) else {}
    detail = meta.get("detail") if isinstance(meta.get("detail"), Mapping) else {}
    config = parsed.get("config") if isinstance(parsed.get("config"), Mapping) else {}

    is_multimsg = (
        app_name == "com.tencent.multimsg"
        or (
            isinstance(config, Mapping)
            and config.get("forward") == 1
            and isinstance(detail, Mapping)
            and bool(detail.get("news") or detail.get("resid") or detail.get("uniseq"))
        )
    )
    if is_multimsg:
        extra_obj: Mapping[str, Any] = {}
        raw_extra = parsed.get("extra")
        if isinstance(raw_extra, Mapping):
            extra_obj = raw_extra
        elif isinstance(raw_extra, str) and raw_extra.strip():
            decoded_extra = _parse_json_object(raw_extra)
            if decoded_extra is not None:
                extra_obj = decoded_extra

        candidate_ids = _dedupe_ids(
            detail.get("resid"),
            detail.get("resId"),
            detail.get("res_id"),
            detail.get("uniseq"),
            detail.get("uniSeq"),
            extra_obj.get("resid"),
            extra_obj.get("res_id"),
            extra_obj.get("filename"),
            extra_obj.get("fileName"),
            parsed.get("resid"),
            parsed.get("res_id"),
            parsed.get("id"),
        )
        source_label = sanitize_inline(detail.get("source"), 80)
        summary_label = sanitize_inline(detail.get("summary"), 100)
        prompt_label = sanitize_inline(parsed.get("prompt"), 100)
        raw_news = detail.get("news") if isinstance(detail.get("news"), list) else []
        news_lines: list[str] = []
        for item in raw_news[:MAX_PREVIEW_LINES]:
            if isinstance(item, Mapping):
                txt = sanitize_inline(item.get("text"), 180)
                if txt:
                    news_lines.append(txt)
            elif isinstance(item, str):
                txt = sanitize_inline(item, 180)
                if txt:
                    news_lines.append(txt)
        preview_lines = tuple(news_lines)
        fallback_preview = _format_nested_preview(
            source=source_label,
            preview_lines=news_lines,
            summary=summary_label,
            brief=prompt_label,
        )
        spec = ForwardCardSpec(
            kind="json_multimsg",
            forward_ids=candidate_ids,
            inline_nodes=None,
            fallback_preview=fallback_preview,
            preview_lines=preview_lines,
            source_label=source_label,
        )
        return CardParseResult(
            is_multimsg=True,
            rendered_text=fallback_preview,
            forward_spec=spec,
        )

    # Ordinary ARK / structmsg JSON card: render prompt, title, desc cleanly.
    prompt = sanitize_inline(parsed.get("prompt"), 120)
    top_desc = sanitize_inline(parsed.get("desc"), 140)
    meta_title = ""
    meta_desc = ""
    meta_tag = ""
    for section in meta.values():
        if not isinstance(section, Mapping):
            continue
        if not meta_title:
            meta_title = sanitize_inline(
                section.get("title") or section.get("title_text") or section.get("name"),
                120,
            )
        if not meta_desc:
            meta_desc = sanitize_inline(
                section.get("desc") or section.get("summary") or section.get("content") or section.get("text"),
                160,
            )
        if not meta_tag:
            meta_tag = sanitize_inline(section.get("tag") or section.get("app_name"), 40)

    detail_parts: list[str] = []
    if meta_title:
        detail_parts.append(meta_title)
    if meta_desc and meta_desc != meta_title and (not meta_title or meta_desc not in meta_title):
        detail_parts.append(meta_desc)
    elif top_desc and top_desc != meta_title and top_desc != prompt:
        detail_parts.append(top_desc)

    if prompt:
        extra_parts = [
            p for p in detail_parts
            if p and p not in prompt and prompt not in p
        ]
        if extra_parts:
            rendered = f"[卡片消息: {prompt} | {' - '.join(extra_parts)}]"
        else:
            rendered = f"[卡片消息: {prompt}]"
        return CardParseResult(is_multimsg=False, rendered_text=rendered)

    if detail_parts:
        prefix = f"{meta_tag} | " if meta_tag and meta_tag not in detail_parts[0] else ""
        return CardParseResult(
            is_multimsg=False,
            rendered_text=f"[卡片消息: {prefix}{' - '.join(detail_parts)}]",
        )
    if meta_tag:
        return CardParseResult(is_multimsg=False, rendered_text=f"[卡片消息: {meta_tag}]")
    return CardParseResult(is_multimsg=False, rendered_text="[卡片消息]")


def _prepare_safe_xml(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    text = raw.strip()
    if not text or len(text) > MAX_CARD_XML_CHARS:
        return ""
    # Unescape CQ/HTML encoding when outer XML tags themselves are escaped.
    if "<" not in text and ("&lt;" in text or "&#60;" in text):
        text = cq_unescape(text).strip()
    elif "&#44;" in text or "&#91;" in text or "&#93;" in text:
        text = text.replace("&#44;", ",").replace("&#91;", "[").replace("&#93;", "]")
    if "<" not in text:
        return ""
    # Defuse XXE / entity expansion declarations before any XML parsing.
    if _XML_DANGEROUS_DECL_RE.search(text):
        return ""
    return text


def _extract_xml_regex_fallback(xml_text: str) -> tuple[dict[str, str], list[str], list[str], str]:
    msg_attrs: dict[str, str] = {}
    m_msg = _XML_MSG_TAG_RE.search(xml_text)
    if m_msg is not None:
        for attr_match in _XML_ATTR_RE.finditer(m_msg.group(1)):
            key = attr_match.group(1)
            val = attr_match.group(2) if attr_match.group(2) is not None else (attr_match.group(3) or "")
            msg_attrs[key] = html.unescape(val).strip()

    titles: list[str] = []
    for match in _XML_TITLE_TAG_RE.finditer(xml_text):
        cleaned = sanitize_inline(html.unescape(_XML_STRIP_TAGS_RE.sub("", match.group(1))), 180)
        if cleaned:
            titles.append(cleaned)

    summaries: list[str] = []
    for match in _XML_SUMMARY_TAG_RE.finditer(xml_text):
        cleaned = sanitize_inline(html.unescape(_XML_STRIP_TAGS_RE.sub("", match.group(1))), 160)
        if cleaned:
            summaries.append(cleaned)

    source = ""
    m_src = _XML_SOURCE_TAG_RE.search(xml_text)
    if m_src is not None:
        for attr_match in _XML_ATTR_RE.finditer(m_src.group(1) or ""):
            if attr_match.group(1).lower() == "name":
                val = attr_match.group(2) if attr_match.group(2) is not None else (attr_match.group(3) or "")
                source = sanitize_inline(html.unescape(val), 80)
                break
        if not source and m_src.group(2):
            source = sanitize_inline(html.unescape(_XML_STRIP_TAGS_RE.sub("", m_src.group(2))), 80)

    return msg_attrs, titles, summaries, source


def parse_card_xml(raw: Any) -> CardParseResult:
    """Safely decode QQ XML ``serviceID="35"`` / ``viewMultiMsg`` and ordinary XML cards."""
    xml_text = _prepare_safe_xml(raw)
    if not xml_text:
        return CardParseResult(is_multimsg=False, rendered_text="")

    msg_attrs: dict[str, str] = {}
    titles: list[str] = []
    summaries: list[str] = []
    source = ""

    root: ET.Element | None = None
    for candidate in (xml_text, _XML_STRAY_AMP_RE.sub("&amp;", xml_text)):
        try:
            root = ET.fromstring(candidate)
            break
        except ET.ParseError:
            continue

    if root is not None:
        msg_elem = root if root.tag.lower().endswith("msg") else root.find(".//msg")
        if msg_elem is not None:
            msg_attrs = {str(k): str(v).strip() for k, v in msg_elem.attrib.items()}
        for elem in root.iter():
            tag = elem.tag.rsplit("}", 1)[-1].lower()
            if tag == "title":
                txt = sanitize_inline("".join(elem.itertext()), 180)
                if txt:
                    titles.append(txt)
            elif tag == "summary":
                txt = sanitize_inline("".join(elem.itertext()), 160)
                if txt:
                    summaries.append(txt)
            elif tag == "source" and not source:
                source = sanitize_inline(elem.attrib.get("name") or "".join(elem.itertext()), 80)
    else:
        msg_attrs, titles, summaries, source = _extract_xml_regex_fallback(xml_text)

    if not msg_attrs and not titles and not summaries and not source:
        return CardParseResult(is_multimsg=False, rendered_text="")

    attrs_lower = {k.lower(): v for k, v in msg_attrs.items()}
    service_id = attrs_lower.get("serviceid", "")
    action = attrs_lower.get("action", "").lower()
    brief = sanitize_inline(attrs_lower.get("brief", ""), 100)
    has_multimsg_id = bool(attrs_lower.get("m_resid") or attrs_lower.get("resid"))
    is_multimsg = (
        service_id == "35"
        or "viewmultimsg" in action
        or (has_multimsg_id and (brief == "[聊天记录]" or "聊天记录" in source or bool(titles)))
    )

    deduped_titles = _dedupe_preserve(titles, limit=MAX_PREVIEW_LINES + 1)
    deduped_summaries = _dedupe_preserve(summaries, limit=4)
    summary_text = " / ".join(deduped_summaries)

    if is_multimsg:
        candidate_ids = _dedupe_ids(*(msg_attrs.get(k) for k in _MULTIMSG_XML_ID_ATTRS))
        heading = ""
        preview_items = list(deduped_titles)
        if len(preview_items) >= 2 and ("聊天记录" in preview_items[0] or ":" not in preview_items[0] and "：" not in preview_items[0]):
            heading = preview_items.pop(0)
        elif len(preview_items) == 1 and "聊天记录" in preview_items[0] and summary_text:
            heading = preview_items.pop(0)
        effective_source = heading or source
        preview_items = preview_items[:MAX_PREVIEW_LINES]
        fallback_preview = _format_nested_preview(
            source=effective_source,
            preview_lines=preview_items,
            summary=summary_text,
            brief=brief,
        )
        spec = ForwardCardSpec(
            kind="xml_multimsg",
            forward_ids=candidate_ids,
            inline_nodes=None,
            fallback_preview=fallback_preview,
            preview_lines=tuple(preview_items),
            source_label=effective_source,
        )
        return CardParseResult(
            is_multimsg=True,
            rendered_text=fallback_preview,
            forward_spec=spec,
        )

    # Ordinary XML card (non-multimsg): render title / summary / source / brief.
    parts: list[str] = []
    if deduped_titles:
        parts.append(" / ".join(deduped_titles[:4]))
    if summary_text and summary_text not in parts:
        parts.append(summary_text)
    if source and source not in " ".join(parts):
        parts.append(source)
    if not parts and brief:
        parts.append(brief)
    if parts:
        return CardParseResult(is_multimsg=False, rendered_text=f"[卡片消息: {' | '.join(parts)}]")
    return CardParseResult(is_multimsg=False, rendered_text="[卡片消息]")


def parse_card_payload(raw: Any, *, hint: str = "") -> CardParseResult:
    """Auto-dispatch JSON or XML card payload with cross-format tolerance."""
    if isinstance(raw, Mapping):
        return parse_card_json(raw)
    if not isinstance(raw, str) or not raw.strip():
        return CardParseResult(is_multimsg=False, rendered_text="")
    stripped = raw.strip()
    looks_xml = stripped.startswith(("<", "&lt;", "&#60;"))
    looks_json = stripped.startswith(("{", "&#123;"))
    if hint == "xml" or (looks_xml and not looks_json):
        res = parse_card_xml(raw)
        if res.is_multimsg or res.rendered_text:
            return res
        return parse_card_json(raw)
    res = parse_card_json(raw)
    if res.is_multimsg or res.rendered_text:
        return res
    return parse_card_xml(raw)


def is_multimsg_json_payload(raw: Any) -> bool:
    return parse_card_json(raw).is_multimsg


def is_multimsg_xml_payload(raw: Any) -> bool:
    return parse_card_xml(raw).is_multimsg


def _spec_from_raw_segment(seg: Mapping[str, Any]) -> ForwardCardSpec | None:
    seg_type = str(seg.get("type") or "").strip().lower()
    seg_data = seg.get("data") if isinstance(seg.get("data"), Mapping) else {}
    if seg_type in ("forward", "forward_msg"):
        inline = node_inline_children(seg)
        ids = extract_forward_candidate_ids(seg)
        if inline or ids:
            return ForwardCardSpec(kind="forward", forward_ids=ids, inline_nodes=inline)
        return None
    if seg_type == "node":
        return ForwardCardSpec(kind="node", inline_nodes=[seg])
    if seg_type == "nodes":
        inline = node_inline_children(seg)
        return ForwardCardSpec(kind="nodes", inline_nodes=inline) if inline else None
    if seg_type == "json":
        parsed = parse_card_payload(seg_data.get("data"), hint="json")
        return parsed.forward_spec if parsed.is_multimsg else None
    if seg_type == "xml":
        parsed = parse_card_payload(seg_data.get("data"), hint="xml")
        return parsed.forward_spec if parsed.is_multimsg else None
    return None


def _specs_from_cq_string(raw_text: str) -> list[ForwardCardSpec]:
    specs: list[ForwardCardSpec] = []
    for _start, _end, cq_type, param_str in iter_cq_tags(raw_text):
        params = parse_cq_params(param_str)
        if cq_type in ("forward", "forward_msg"):
            ids = _dedupe_ids(*(params.get(k) for k in _FORWARD_ID_KEYS))
            if ids:
                specs.append(ForwardCardSpec(kind="forward", forward_ids=ids))
        elif cq_type in ("json", "xml"):
            parsed = parse_card_payload(params.get("data"), hint=cq_type)
            if parsed.is_multimsg and parsed.forward_spec is not None:
                specs.append(parsed.forward_spec)
    return specs


def _component_direct_spec(part: Any, *, idx: int) -> ForwardCardSpec | None:
    kind = component_kind(part)
    if kind == "Nodes":
        nodes = list(getattr(part, "nodes", ()) or ())
        return ForwardCardSpec(kind="nodes", inline_nodes=nodes, component=part, component_index=idx)
    if kind == "Node":
        return ForwardCardSpec(kind="node", inline_nodes=[part], component=part, component_index=idx)
    if kind == "Forward":
        ids = extract_forward_candidate_ids(part)
        inline = node_inline_children(part)
        return ForwardCardSpec(
            kind="forward",
            forward_ids=ids,
            inline_nodes=inline,
            component=part,
            component_index=idx,
        )
    if kind == "Json":
        parsed = parse_card_payload(getattr(part, "data", None), hint="json")
        if parsed.is_multimsg and parsed.forward_spec is not None:
            spec = parsed.forward_spec
            return ForwardCardSpec(
                kind=spec.kind,
                forward_ids=spec.forward_ids,
                inline_nodes=spec.inline_nodes,
                fallback_preview=spec.fallback_preview,
                preview_lines=spec.preview_lines,
                source_label=spec.source_label,
                component=part,
                component_index=idx,
            )
    if kind == "Xml":
        parsed = parse_card_payload(getattr(part, "data", None), hint="xml")
        if parsed.is_multimsg and parsed.forward_spec is not None:
            spec = parsed.forward_spec
            return ForwardCardSpec(
                kind=spec.kind,
                forward_ids=spec.forward_ids,
                inline_nodes=spec.inline_nodes,
                fallback_preview=spec.fallback_preview,
                preview_lines=spec.preview_lines,
                source_label=spec.source_label,
                component=part,
                component_index=idx,
            )
    return None


def _match_raw_forward_specs(
    parts: tuple[Any, ...],
    raw_segs: tuple[Mapping[str, Any], ...],
) -> tuple[list[ForwardCardSpec], set[int]]:
    """Correlate parsed components with ``raw_message['message']`` to recover stripped/Unknown forwards."""
    direct_specs: list[ForwardCardSpec] = []
    raw_forward_entries: list[tuple[int, ForwardCardSpec]] = []
    for raw_idx, seg in enumerate(raw_segs):
        raw_spec = _spec_from_raw_segment(seg)
        if raw_spec is not None:
            raw_forward_entries.append((raw_idx, raw_spec))

    used_raw_indices: set[int] = set()
    unknown_indices: list[int] = []

    for idx, part in enumerate(parts):
        kind = component_kind(part)
        if kind == "Unknown":
            unknown_indices.append(idx)
            continue
        spec = _component_direct_spec(part, idx=idx)
        if spec is None:
            continue
        # Enrich vanilla Pydantic Forward (which strips inline ``content`` & non-``id`` aliases)
        # from its corresponding raw segment when present.
        matched_raw: tuple[int, ForwardCardSpec] | None = None
        for raw_idx, raw_spec in raw_forward_entries:
            if raw_idx in used_raw_indices:
                continue
            if raw_spec.kind == spec.kind and (
                not spec.forward_ids
                or not raw_spec.forward_ids
                or bool(set(spec.forward_ids) & set(raw_spec.forward_ids))
            ):
                matched_raw = (raw_idx, raw_spec)
                break
        if matched_raw is not None:
            raw_idx, raw_spec = matched_raw
            used_raw_indices.add(raw_idx)
            merged_ids = _dedupe_ids(*spec.forward_ids, *raw_spec.forward_ids)
            merged_inline = spec.inline_nodes if spec.inline_nodes else raw_spec.inline_nodes
            spec = ForwardCardSpec(
                kind=spec.kind,
                forward_ids=merged_ids,
                inline_nodes=merged_inline,
                fallback_preview=spec.fallback_preview or raw_spec.fallback_preview,
                preview_lines=spec.preview_lines or raw_spec.preview_lines,
                source_label=spec.source_label or raw_spec.source_label,
                component=part,
                component_index=idx,
            )
        direct_specs.append(spec)

    # Recover vanilla AstrBot Unknown downgrades backed by raw forward / json(multimsg) / xml(viewMultiMsg).
    recovered_unknown_part_indices: set[int] = set()
    unmatched_raw = [
        (raw_idx, raw_spec)
        for raw_idx, raw_spec in raw_forward_entries
        if raw_idx not in used_raw_indices
    ]
    if unknown_indices and unmatched_raw:
        # Pair by exact component index first when chains align 1-to-1, then sequentially.
        unmatched_by_raw_idx = dict(unmatched_raw)
        remaining_unknowns: list[int] = []
        used_recovered_raw: set[int] = set()
        for u_idx in unknown_indices:
            if u_idx in unmatched_by_raw_idx:
                raw_spec = unmatched_by_raw_idx[u_idx]
                used_recovered_raw.add(u_idx)
                recovered_unknown_part_indices.add(u_idx)
                direct_specs.append(
                    ForwardCardSpec(
                        kind=raw_spec.kind,
                        forward_ids=raw_spec.forward_ids,
                        inline_nodes=raw_spec.inline_nodes,
                        fallback_preview=raw_spec.fallback_preview,
                        preview_lines=raw_spec.preview_lines,
                        source_label=raw_spec.source_label,
                        component=parts[u_idx],
                        component_index=u_idx,
                    )
                )
            else:
                remaining_unknowns.append(u_idx)
        leftover_raw = [
            raw_spec for raw_idx, raw_spec in unmatched_raw if raw_idx not in used_recovered_raw
        ]
        for u_idx, raw_spec in zip(remaining_unknowns, leftover_raw):
            recovered_unknown_part_indices.add(u_idx)
            direct_specs.append(
                ForwardCardSpec(
                    kind=raw_spec.kind,
                    forward_ids=raw_spec.forward_ids,
                    inline_nodes=raw_spec.inline_nodes,
                    fallback_preview=raw_spec.fallback_preview,
                    preview_lines=raw_spec.preview_lines,
                    source_label=raw_spec.source_label,
                    component=parts[u_idx],
                    component_index=u_idx,
                )
            )
    elif not direct_specs and unknown_indices and not raw_segs:
        # Handle string-encoded raw CQ message alongside Unknown components.
        cq_raw = raw_message_cq_string_for_unknown(parts)
        if cq_raw:
            cq_specs = _specs_from_cq_string(cq_raw)
            for u_idx, cq_spec in zip(unknown_indices, cq_specs):
                recovered_unknown_part_indices.add(u_idx)
                direct_specs.append(
                    ForwardCardSpec(
                        kind=cq_spec.kind,
                        forward_ids=cq_spec.forward_ids,
                        inline_nodes=cq_spec.inline_nodes,
                        fallback_preview=cq_spec.fallback_preview,
                        preview_lines=cq_spec.preview_lines,
                        source_label=cq_spec.source_label,
                        component=parts[u_idx],
                        component_index=u_idx,
                    )
                )

    direct_specs.sort(key=lambda item: item.component_index if item.component_index is not None else 10**9)
    return direct_specs, recovered_unknown_part_indices


def raw_message_cq_string_for_unknown(parts: tuple[Any, ...]) -> str:
    for part in parts:
        if component_kind(part) == "Unknown":
            raw_text = getattr(part, "text", None)
            if isinstance(raw_text, str) and "[CQ:" in raw_text:
                return raw_text
    return ""


def inspect_top_level_forwards(event: Any) -> tuple[tuple[ForwardCardSpec, ...], frozenset[int]]:
    """Return ``(specs, recovered_unknown_indices)`` for top-level forwards on ``event``."""
    parts = message_components(event)
    raw_segs = raw_message_segments(event)
    specs, recovered_unknown = _match_raw_forward_specs(parts, raw_segs)
    if not specs and (not parts or any(component_kind(p) == "Unknown" for p in parts)):
        cq_str = raw_message_cq_string(event)
        if cq_str:
            cq_specs = _specs_from_cq_string(cq_str)
            if cq_specs:
                unknown_idxs = [i for i, p in enumerate(parts) if component_kind(p) == "Unknown"]
                rec: set[int] = set()
                attached: list[ForwardCardSpec] = []
                for idx, cq_spec in enumerate(cq_specs):
                    comp = parts[unknown_idxs[idx]] if idx < len(unknown_idxs) else None
                    c_idx = unknown_idxs[idx] if idx < len(unknown_idxs) else None
                    if c_idx is not None:
                        rec.add(c_idx)
                    attached.append(
                        ForwardCardSpec(
                            kind=cq_spec.kind,
                            forward_ids=cq_spec.forward_ids,
                            inline_nodes=cq_spec.inline_nodes,
                            fallback_preview=cq_spec.fallback_preview,
                            preview_lines=cq_spec.preview_lines,
                            source_label=cq_spec.source_label,
                            component=comp,
                            component_index=c_idx,
                        )
                    )
                return tuple(attached), frozenset(rec)
    return tuple(specs), frozenset(recovered_unknown)


def extract_top_level_forward_specs(event: Any) -> tuple[ForwardCardSpec, ...]:
    specs, _ = inspect_top_level_forwards(event)
    return specs


def top_level_forward_components(event: Any) -> tuple[Any, ...]:
    """Return all top-level forward-bearing components without descending into Reply."""
    specs, _ = inspect_top_level_forwards(event)
    return tuple(spec.component for spec in specs if spec.component is not None)


async def resolve_bare_image_via_onebot(
    call_action: Any,
    candidate: str,
    *,
    self_id: int | str | None = None,
    fetch_timeout: float = 5.0,
    deadline: float,
    clock=time.monotonic,
) -> str:
    """Resolve a bare OneBot image filename/MD5 via ``get_image`` (with ``self_id`` routing)."""
    if not callable(call_action) or not candidate:
        return ""
    id_candidates = [candidate]
    dot = candidate.rfind(".")
    if dot > 0 and candidate[dot:].lower() in _IMAGE_EXTENSIONS:
        stem = candidate[:dot]
        if stem and stem not in id_candidates:
            id_candidates.append(stem)

    routing: dict[str, Any] = {"self_id": self_id} if self_id is not None else {}
    attempts: list[dict[str, Any]] = []
    for item in id_candidates:
        attempts.append({**routing, "file": item})
        attempts.append({**routing, "file_id": item})

    for params in attempts:
        remaining = deadline - clock()
        if remaining <= 0.05:
            return ""
        timeout = min(fetch_timeout, remaining)
        try:
            raw = await asyncio.wait_for(call_action("get_image", **params), timeout=timeout)
        except asyncio.TimeoutError:
            return ""
        except asyncio.CancelledError:
            raise
        except Exception:
            continue
        if not isinstance(raw, Mapping):
            continue
        data = raw.get("data") if isinstance(raw.get("data"), Mapping) else raw
        if not isinstance(data, Mapping):
            continue
        url = normalize_image_ref(data.get("url"))
        if url:
            return url
        raw_b64 = data.get("base64")
        if isinstance(raw_b64, str) and raw_b64.strip():
            b64_clean = raw_b64.strip()
            if b64_clean.lower().startswith(("data:image/", "base64://")):
                normalized = normalize_image_ref(b64_clean)
            else:
                normalized = normalize_image_ref(f"base64://{b64_clean}")
            if normalized:
                return normalized
        file_ref = normalize_image_ref(data.get("file"))
        if file_ref:
            return file_ref
    return ""


def forward_image_temp_root() -> Path:
    try:
        from astrbot.core.utils.astrbot_path import get_astrbot_temp_path
        root = Path(get_astrbot_temp_path()) / FORWARD_IMAGE_TEMP_SUBDIR
    except Exception:
        root = Path(tempfile.gettempdir()) / FORWARD_IMAGE_TEMP_SUBDIR
    return root


def verified_materialized_image_path(path_value: Any) -> str:
    """Return canonical local path ONLY if it is a regular non-symlink file inside our temp dir."""
    if not isinstance(path_value, str) or not path_value.strip():
        return ""
    try:
        candidate = Path(path_value)
        if candidate.is_symlink() or not candidate.is_file():
            return ""
        resolved = candidate.resolve()
        root = forward_image_temp_root().resolve()
        if not resolved.is_relative_to(root):
            return ""
        return str(resolved)
    except OSError:
        return ""


def verified_materialized_image_map(event: Any) -> dict[str, str]:
    getter = getattr(event, "get_extra", None)
    raw = getter(MATERIALIZED_FORWARD_IMAGES_EXTRA) if callable(getter) else None
    if not isinstance(raw, Mapping):
        return {}
    verified: dict[str, str] = {}
    for ref, local_path in raw.items():
        norm_ref = normalize_image_ref(ref)
        safe_path = verified_materialized_image_path(local_path)
        if norm_ref and safe_path:
            verified[norm_ref] = safe_path
    return verified


def carry_materialized_forward_images(
    target_event: Any,
    source_events: tuple[Any, ...] | list[Any],
) -> dict[str, str]:
    """Carry verified materialized forward image mappings onto ``target_event``."""
    merged = verified_materialized_image_map(target_event)
    tracker = getattr(target_event, "track_temporary_local_file", None)
    changed = False
    for src in source_events:
        if src is None or src is target_event:
            continue
        for ref, local_path in verified_materialized_image_map(src).items():
            if ref not in merged:
                merged[ref] = local_path
                changed = True
                if callable(tracker):
                    try:
                        tracker(local_path)
                    except Exception:
                        pass
    if changed and merged:
        setter = getattr(target_event, "set_extra", None)
        if callable(setter):
            try:
                setter(MATERIALIZED_FORWARD_IMAGES_EXTRA, merged)
            except Exception:
                pass
    return merged


def _decode_inline_image_bytes(ref: str, *, maximum_bytes: int = MAX_IMAGE_BYTES) -> bytes | None:
    lower = ref.lower()
    encoded = ""
    if lower.startswith("base64://"):
        encoded = ref[len("base64://"):]
    elif lower.startswith("data:image/"):
        comma = ref.find(",")
        if comma < 0:
            return None
        encoded = ref[comma + 1:]
    else:
        return None
    if not encoded or len(encoded) > (maximum_bytes + 2) // 3 * 4 + 16:
        return None
    try:
        raw = base64.b64decode(encoded, validate=True)
    except Exception:
        return None
    if not raw or len(raw) > maximum_bytes:
        return None
    return raw


def _write_temp_forward_image(content: bytes, mime_type: str) -> str:
    root = forward_image_temp_root()
    root.mkdir(parents=True, exist_ok=True)
    suffix = _MIME_EXTENSIONS.get(mime_type, ".png")
    digest16 = hashlib.sha256(content).hexdigest()[:16]
    dest = root / f"fwd_{digest16}_{uuid4().hex[:8]}{suffix}"
    dest.write_bytes(content)
    return str(dest.resolve())


async def materialize_forward_images(
    event: Any,
    *,
    parsed: Mapping[str, Any] | None = None,
    prepared: Mapping[str, Any] | None = None,
    max_images: int = 6,
    timeout: float = DEFAULT_IMAGE_MATERIALIZE_TIMEOUT_SECONDS,
    fetcher: Callable[[str], Any] | None = None,
    image_inspector: Callable[[bytes, int], Any] | None = None,
) -> dict[str, str]:
    """Safely download, verify, and temp-track bounded forward images before LLM injection.

    Immune to vanilla AstrBot skipping post-hook localization and QQ ``rkey``
    expiration. Only downloads up to ``max_images`` safe remote/inline refs,
    verifies image bytes via :func:`astrbot_host.media.inspect_image`, writes
    into the dedicated ``companion_forward_images`` temp root, and registers
    cleanup via ``event.track_temporary_local_file``.
    """
    if isinstance(prepared, Mapping) and prepared.get("forward_adaptation_enabled") is False:
        return {}
    if parsed is None:
        from .core_reply_forwards import get_parsed_forwards
        parsed = get_parsed_forwards(event)
    if not isinstance(parsed, Mapping):
        return {}
    raw_urls = parsed.get("image_urls")
    if not isinstance(raw_urls, (list, tuple)) or not raw_urls:
        return {}

    cap = max(0, int(max_images))
    if cap == 0:
        return {}

    existing = verified_materialized_image_map(event)
    targets: list[str] = []
    seen: set[str] = set()
    for raw_ref in raw_urls:
        norm = normalize_image_ref(raw_ref)
        if not norm or norm in seen:
            continue
        seen.add(norm)
        targets.append(norm)
        if len(targets) >= cap:
            break
    if not targets:
        return existing

    from .media import fetch_image, inspect_image

    fetch_fn = fetcher if callable(fetcher) else fetch_image
    inspect_fn = image_inspector if callable(image_inspector) else inspect_image
    tracker = getattr(event, "track_temporary_local_file", None)
    deadline = time.monotonic() + max(0.2, float(timeout))
    updated = dict(existing)

    for idx, ref in enumerate(targets):
        if ref in updated:
            continue
        remaining = deadline - time.monotonic()
        if remaining <= 0.05:
            break
        try:
            if ref.lower().startswith(("http://", "https://")):
                raw_bytes = await asyncio.wait_for(
                    fetch_fn(ref),
                    timeout=min(remaining, max(0.2, float(timeout))),
                )
            else:
                raw_bytes = _decode_inline_image_bytes(ref)
            if not isinstance(raw_bytes, (bytes, bytearray)) or not raw_bytes:
                continue
            captured = (
                inspect_fn(bytes(raw_bytes), idx)
                if callable(image_inspector)
                else await asyncio.to_thread(inspect_fn, bytes(raw_bytes), idx)
            )
            if captured is None:
                continue
            descriptor = getattr(captured, "descriptor", None)
            mime_type = str(getattr(descriptor, "mime_type", "") or "image/png")
            content = getattr(captured, "content", None)
            if not isinstance(content, (bytes, bytearray)) or not content:
                content = bytes(raw_bytes)
            local_path = await asyncio.to_thread(_write_temp_forward_image, bytes(content), mime_type)
            if callable(tracker):
                try:
                    tracker(local_path)
                except Exception:
                    pass
            updated[ref] = local_path
        except asyncio.CancelledError:
            raise
        except Exception as error:
            logger.debug(
                "[CompanionV2] 合并转发内嵌图片本地物化跳过 idx=%d error_type=%s",
                idx, type(error).__name__,
            )
            continue

    if updated:
        setter = getattr(event, "set_extra", None)
        if callable(setter):
            try:
                setter(MATERIALIZED_FORWARD_IMAGES_EXTRA, updated)
            except Exception:
                pass
    return updated
