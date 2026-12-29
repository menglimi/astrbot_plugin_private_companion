"""Shared upstream voice STT extra & transcript helpers for private, group, and core reply paths."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
import re
from urllib.parse import urlparse

from companion_v2.conversation.group_lurking_buffer import (
    AUDIO_FILE_EXTENSIONS,
    is_audio_file_name,
)


VOICE_TRANSCRIPT_PREFIX = "[语音转写] "
ASTRBOT_STT_TRANSCRIPTS_EXTRA = "astrbot_stt_transcripts"
STT_EXTRA_KEYS = {
    "transcript": ("_hear_voice_transcript", "_gemini_stt_transcript"),
    "raw_text": ("_hear_voice_raw_text", "_gemini_stt_raw_text"),
    "file_transcripts": ("_hear_voice_file_transcripts", "_gemini_stt_file_transcripts"),
    "has_quoted": ("_hear_voice_has_quoted", "_gemini_stt_has_quoted"),
    "should_reply": ("_hear_voice_should_reply", "_gemini_stt_should_reply"),
    "cache_only": ("_hear_voice_cache_only", "_gemini_stt_cache_only"),
    "non_hijacking": ("_hear_voice_non_hijacking", "_gemini_stt_non_hijacking"),
    "hijacked": ("_hear_voice_hijacked", "_gemini_stt_hijacked"),
    "notify_only_sent": ("_hear_voice_notify_only_sent", "_gemini_stt_notify_only_sent"),
    "done": ("_hear_voice_done", "_gemini_stt_done"),
    "status": ("_hear_voice_status", "_gemini_stt_status"),
}

_AUDIO_FILE_PLAIN_LINE_RE = re.compile(
    r"^\[(?P<quoted>引用)?音频文件(?:\s+(?P<name>[^\]\n]+?))?(?:\s*[（(][^）)\n]+[）)])?\s*\][：:]\s*(?P<text>.+)$"
)


def _get(value, name, default=None):
    return value.get(name, default) if isinstance(value, Mapping) else getattr(value, name, default)


def _component_kind(part):
    kind = _get(part, "type")
    return getattr(kind, "value", kind)


def read_stt_extra(event, field: str, default=None):
    """Read upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）extra, preferring ``_hear_voice_*``."""
    if event is None:
        return default
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return default
    for key in STT_EXTRA_KEYS[field]:
        val = getter(key)
        if val is not None:
            return val
    return default


def has_external_stt_extra(event) -> bool:
    """Return True when upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）wrote any STT extra on ``event``."""
    if event is None:
        return False
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return False
    if getter(ASTRBOT_STT_TRANSCRIPTS_EXTRA) is not None:
        return True
    return any(
        getter(key) is not None
        for keys in STT_EXTRA_KEYS.values()
        for key in keys
    )


def _clean_stt_text(value) -> str:
    if not isinstance(value, str):
        return ""
    return value.replace("\x00", "").strip()[:8192]


def _structured_stt_transcript(entries, *, rich: bool = False) -> str:
    if not isinstance(entries, (list, tuple)):
        return ""
    field_names = ("rich_text", "raw_text") if rich else ("transcript",)
    pieces = []
    for item in entries:
        if not isinstance(item, Mapping):
            continue
        for name in field_names:
            cleaned = _clean_stt_text(item.get(name))
            if cleaned:
                pieces.append(cleaned)
                break
    if not pieces:
        return ""
    sep = "\n\n" if rich else "\n"
    return sep.join(pieces).strip()[:8192]


def _detect_stt_source(event) -> str:
    if event is None:
        return "hear_voice"
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return "hear_voice"
    if any(getter(keys[0]) is not None for keys in STT_EXTRA_KEYS.values()):
        return "hear_voice"
    if any(getter(keys[1]) is not None for keys in STT_EXTRA_KEYS.values()):
        return "gemini_stt"
    return "hear_voice"


def trusted_stt_extra_with_source(event) -> tuple[str, str]:
    """Read upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*`` / ``astrbot_stt_transcripts``）transcript and source strictly."""
    if event is None:
        return "", ""
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return "", ""
    for key, source in (
        ("_hear_voice_transcript", "hear_voice"),
        ("_gemini_stt_transcript", "gemini_stt"),
    ):
        cleaned = _clean_stt_text(getter(key))
        if cleaned:
            return cleaned, source
    structured_plain = _structured_stt_transcript(getter(ASTRBOT_STT_TRANSCRIPTS_EXTRA), rich=False)
    if structured_plain:
        return structured_plain, _detect_stt_source(event)
    for key, source in (
        ("_hear_voice_raw_text", "hear_voice"),
        ("_gemini_stt_raw_text", "gemini_stt"),
    ):
        cleaned = _clean_stt_text(getter(key))
        if cleaned:
            return cleaned, source
    structured_rich = _structured_stt_transcript(getter(ASTRBOT_STT_TRANSCRIPTS_EXTRA), rich=True)
    if structured_rich:
        return structured_rich, _detect_stt_source(event)
    return "", ""


def trusted_stt_extra_transcript(event) -> str:
    """Read upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*`` / ``astrbot_stt_transcripts``）extra transcript strictly."""
    text, _ = trusted_stt_extra_with_source(event)
    return text


def trusted_stt_transcript(event) -> str:
    """Read upstream ``astrbot_plugin_hear_voice``（兼容 ``_gemini_stt_*``）extra transcript safely; only trust ``[语音转写]`` Plain if paired with native Record."""
    text = trusted_stt_extra_transcript(event)
    if text:
        return text
    parts = getattr(getattr(event, "message_obj", None), "message", ())
    if isinstance(parts, (list, tuple)):
        has_record = any(_component_kind(part) == "Record" for part in parts)
        if has_record:
            for part in parts:
                if _component_kind(part) == "Plain":
                    raw = _get(part, "text", "")
                    if isinstance(raw, str) and raw.startswith(VOICE_TRANSCRIPT_PREFIX):
                        body = _clean_stt_text(raw[len(VOICE_TRANSCRIPT_PREFIX):])
                        if body:
                            return body
    return ""


def _normalize_audio_basename(value) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", "", value).strip()
    if not cleaned or cleaned.startswith("base64://"):
        return ""
    parsed = urlparse(cleaned).path if "://" in cleaned else cleaned
    normalized = parsed.replace("\\", "/").rstrip("/")
    if not normalized:
        return ""
    return Path(normalized).name.strip().casefold()


def _entry_component_kind(entry: Mapping) -> str:
    for key in ("component_kind", "source_component_kind", "kind"):
        raw = entry.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip().lower()
    return ""


def _entry_filename(entry: Mapping) -> str:
    for key in ("filename", "file_name", "name"):
        raw = entry.get(key)
        if isinstance(raw, str) and raw.strip():
            return _normalize_audio_basename(raw)
    return ""


def _entry_transcript_text(entry: Mapping) -> str:
    for key in ("transcript", "rich_text", "raw_text"):
        cleaned = _clean_stt_text(entry.get(key))
        if cleaned:
            return cleaned
    return ""


def structured_stt_entries(event) -> tuple[Mapping, ...]:
    """Return structured entries from ``astrbot_stt_transcripts`` extra if present."""
    if event is None:
        return ()
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return ()
    entries = getter(ASTRBOT_STT_TRANSCRIPTS_EXTRA)
    if not isinstance(entries, (list, tuple)):
        return ()
    return tuple(item for item in entries if isinstance(item, Mapping))


def _event_record_and_audio_file_counts(event) -> tuple[int, int, int, int]:
    """Return ``(direct_records, quoted_records, direct_audio_files, quoted_audio_files)`` safely."""
    msg_obj = getattr(event, "message_obj", None)
    if msg_obj is None:
        return 0, 0, 0, 0
    native_parts = getattr(msg_obj, "message", ())
    raw_msg = getattr(msg_obj, "raw_message", None)
    raw_segments = raw_msg.get("message") if isinstance(raw_msg, Mapping) and isinstance(raw_msg.get("message"), list) else ()

    direct_records = 0
    quoted_records = 0
    direct_audio_files = 0
    quoted_audio_files = 0
    saw_native_file = False

    def _is_native_audio_file(part) -> bool:
        raw_file = getattr(part, "file_", "") if hasattr(part, "file_") else getattr(part, "file", "")
        candidates = (
            getattr(part, "name", ""),
            raw_file,
            getattr(part, "path", ""),
            getattr(part, "url", ""),
        )
        return any(is_audio_file_name(c) for c in candidates)

    if isinstance(native_parts, (list, tuple)):
        for part in native_parts:
            kind = _component_kind(part)
            if kind == "Record":
                direct_records += 1
            elif kind == "Reply":
                chain = getattr(part, "chain", None)
                if isinstance(chain, (list, tuple)):
                    for item in chain:
                        item_kind = _component_kind(item)
                        if item_kind == "Record":
                            quoted_records += 1
                        elif item_kind == "File" and _is_native_audio_file(item):
                            quoted_audio_files += 1
            elif kind == "File":
                saw_native_file = True
                if _is_native_audio_file(part):
                    direct_audio_files += 1

    if isinstance(raw_segments, list):
        raw_record_count = 0
        raw_audio_file_count = 0
        for seg in raw_segments:
            if not isinstance(seg, Mapping):
                continue
            seg_type = str(seg.get("type") or "").strip().lower()
            data = seg.get("data") if isinstance(seg.get("data"), Mapping) else {}
            if seg_type == "record":
                raw_record_count += 1
            elif seg_type == "file":
                if any(
                    is_audio_file_name(data.get(k))
                    for k in ("name", "file_name", "file", "url")
                ):
                    raw_audio_file_count += 1
        direct_records = max(direct_records, raw_record_count)
        if not saw_native_file:
            direct_audio_files = max(direct_audio_files, raw_audio_file_count)

    return direct_records, quoted_records, direct_audio_files, quoted_audio_files


def _raw_user_plain_lines(event) -> set[str]:
    """Collect stripped text lines authored by the human sender in ``raw_message``."""
    lines: set[str] = set()
    msg_obj = getattr(event, "message_obj", None)
    raw_msg = getattr(msg_obj, "raw_message", None)
    if not isinstance(raw_msg, Mapping):
        return lines
    raw_segments = raw_msg.get("message")
    if isinstance(raw_segments, list):
        for seg in raw_segments:
            if not isinstance(seg, Mapping):
                continue
            if str(seg.get("type") or "").strip().lower() != "text":
                continue
            data = seg.get("data")
            txt = data.get("text") if isinstance(data, Mapping) else None
            if isinstance(txt, str) and txt.strip():
                for line in txt.splitlines():
                    stripped = line.strip()
                    if stripped:
                        lines.add(stripped)
    raw_text = raw_msg.get("raw_message")
    if isinstance(raw_text, str) and raw_text.strip():
        for line in raw_text.splitlines():
            stripped = line.strip()
            if stripped:
                lines.add(stripped)
    return lines


def _plain_line_backed_by_trusted_stt_extra(
    event,
    candidate_text: str,
    *,
    entries: tuple[Mapping, ...],
    target: str,
    wanted_source: str,
) -> bool:
    """Verify a synthetic audio-file Plain line is backed by an eligible trusted STT extra."""
    clean_candidate = _clean_stt_text(candidate_text)
    if not clean_candidate:
        return False

    if entries:
        # When structured entries exist, ONLY non-record entries whose filename matches (or is unset)
        # and whose source matches can back this audio file line.
        for entry in entries:
            if _entry_component_kind(entry) == "record":
                continue
            entry_name = _entry_filename(entry)
            if entry_name and target and entry_name != target:
                continue
            entry_source = str(entry.get("source") or "").strip().lower()
            if wanted_source and entry_source and entry_source != wanted_source:
                continue
            et = _entry_transcript_text(entry)
            if et and (clean_candidate == et or clean_candidate in et):
                return True
        return False

    # Flat STT extras only (no structured entries): must be backed by the flat transcript extra.
    flat_texts: list[str] = []
    for key in ("transcript", "raw_text"):
        val = _clean_stt_text(read_stt_extra(event, key))
        if val:
            flat_texts.append(val)
    return any(clean_candidate == ft or clean_candidate in ft for ft in flat_texts)


def trusted_record_stt_transcript(event) -> str:
    """Read trusted transcript intended for native ``Record`` components (skipping file-only entries)."""
    entries = structured_stt_entries(event)
    if entries:
        record_entries = [
            item for item in entries
            if _entry_component_kind(item) != "file"
        ]
        if record_entries:
            plain = _structured_stt_transcript(record_entries, rich=False)
            if plain:
                return plain
            rich = _structured_stt_transcript(record_entries, rich=True)
            if rich:
                return rich
        elif all(_entry_component_kind(item) == "file" for item in entries):
            return ""
    return trusted_stt_transcript(event)


def trusted_audio_file_transcript_with_source(
    event,
    *,
    filename: str = "",
    source_kind: str = "",
    allow_single_file_fallback: bool = True,
) -> tuple[str, str]:
    """Read a trusted external STT transcript linked to an audio ``File`` attachment.

    Resolution order (strictly backed by trusted STT extras, preventing user-text spoofing):
    1. Exact filename match inside ``astrbot_stt_transcripts`` (preferring matching ``source``).
    2. Dedicated file-transcript mapping extra (``_hear_voice_file_transcripts`` / legacy alias).
    3. Explicit ``component_kind == "file"`` entries in ``astrbot_stt_transcripts`` without filename.
    4. Synthetic ``[音频文件 <name>]: ...`` Plain lines when ``has_external_stt_extra(event)`` is True.
    5. Single-audio-file fallback to ``astrbot_stt_transcripts`` / ``_hear_voice_transcript`` only when
       unambiguous (no conflicting ``Record`` or mismatching filenames).
    """
    if event is None or not has_external_stt_extra(event):
        return "", ""

    target = _normalize_audio_basename(filename)
    wanted_source = str(source_kind or "").strip().lower()
    detected_source = _detect_stt_source(event)
    entries = structured_stt_entries(event)

    # 1. Filename-linked match in astrbot_stt_transcripts.
    if target and entries:
        for strict_source in (True, False):
            if strict_source and not wanted_source:
                continue
            for entry in entries:
                entry_name = _entry_filename(entry)
                if not entry_name or entry_name != target:
                    continue
                entry_source = str(entry.get("source") or "").strip().lower()
                if strict_source and entry_source != wanted_source:
                    continue
                if not strict_source and wanted_source and entry_source and entry_source != wanted_source:
                    continue
                text = _entry_transcript_text(entry)
                if text:
                    return text, detected_source

    # 2. Optional dedicated file-transcript mapping extra.
    file_map = read_stt_extra(event, "file_transcripts")
    if target and isinstance(file_map, Mapping):
        for raw_key, raw_val in file_map.items():
            if _normalize_audio_basename(raw_key) != target:
                continue
            if isinstance(raw_val, Mapping):
                text = _entry_transcript_text(raw_val)
            else:
                text = _clean_stt_text(raw_val)
            if text:
                return text, detected_source
    elif target and isinstance(file_map, (list, tuple)):
        for item in file_map:
            if not isinstance(item, Mapping):
                continue
            if _entry_filename(item) != target:
                continue
            item_source = str(item.get("source") or "").strip().lower()
            if wanted_source and item_source and item_source != wanted_source:
                continue
            text = _entry_transcript_text(item)
            if text:
                return text, detected_source

    # 3. Explicit component_kind == "file" entries without filename.
    if entries:
        file_entries = [
            item for item in entries
            if _entry_component_kind(item) == "file"
            and (not wanted_source or not str(item.get("source") or "").strip() or str(item.get("source") or "").strip().lower() == wanted_source)
        ]
        unnamed_file_entries = [item for item in file_entries if not _entry_filename(item)]
        if len(unnamed_file_entries) == 1 and (not target or len(file_entries) == 1):
            text = _entry_transcript_text(unnamed_file_entries[0])
            if text:
                return text, detected_source

    # 4. Synthetic Plain lines emitted by upstream STT:
    #    - MUST NOT originate from user-authored raw_message text segments (anti-spoofing!)
    #    - MUST be backed by an eligible trusted STT extra payload on this event!
    if target:
        native_parts = getattr(getattr(event, "message_obj", None), "message", ())
        if isinstance(native_parts, (list, tuple)):
            user_raw_lines = _raw_user_plain_lines(event)
            for part in native_parts:
                if _component_kind(part) != "Plain":
                    continue
                raw = _get(part, "text", "")
                if not isinstance(raw, str) or not raw.strip():
                    continue
                for line in raw.splitlines():
                    stripped_line = line.strip()
                    if not stripped_line or stripped_line in user_raw_lines:
                        continue
                    match = _AUDIO_FILE_PLAIN_LINE_RE.match(stripped_line)
                    if match is None:
                        continue
                    is_quoted_line = bool(match.group("quoted"))
                    if wanted_source == "direct" and is_quoted_line:
                        continue
                    if wanted_source == "quoted" and not is_quoted_line:
                        continue
                    line_name = _normalize_audio_basename(match.group("name") or "")
                    if line_name == target:
                        text = _clean_stt_text(match.group("text"))
                        if text and _plain_line_backed_by_trusted_stt_extra(
                            event,
                            text,
                            entries=entries,
                            target=target,
                            wanted_source=wanted_source,
                        ):
                            return text, detected_source

    # 5. Unambiguous single-audio-file fallback when no conflicting Record/filename exists.
    if not allow_single_file_fallback:
        return "", ""

    direct_records, quoted_records, direct_audio_files, quoted_audio_files = _event_record_and_audio_file_counts(event)
    if entries:
        # If entries already carry explicit non-matching filenames for this scope, do not cross-assign.
        scoped_entries = [
            item for item in entries
            if not wanted_source
            or not str(item.get("source") or "").strip()
            or str(item.get("source") or "").strip().lower() == wanted_source
        ]
        if not scoped_entries:
            return "", ""
        if target and any(_entry_filename(item) and _entry_filename(item) != target for item in scoped_entries):
            return "", ""
        if any(_entry_component_kind(item) == "record" for item in scoped_entries):
            return "", ""
        if len(scoped_entries) == 1:
            if wanted_source == "quoted" and (quoted_records > 0 or quoted_audio_files > 1):
                return "", ""
            if wanted_source != "quoted" and (direct_records > 0 or direct_audio_files > 1):
                return "", ""
            text = _entry_transcript_text(scoped_entries[0])
            if text:
                return text, detected_source
        return "", ""

    # No structured entries: allow fallback to flat _hear_voice_transcript ONLY when unambiguous.
    has_quoted_flag = read_stt_extra(event, "has_quoted")
    if wanted_source == "quoted":
        if (
            quoted_records > 0
            or quoted_audio_files > 1
            or has_quoted_flag is False
            or ((direct_records > 0 or direct_audio_files > 0) and has_quoted_flag is not True)
        ):
            return "", ""
    else:
        if (
            direct_records > 0
            or direct_audio_files > 1
            or quoted_records > 0
            or quoted_audio_files > 0
            or has_quoted_flag is True
        ):
            return "", ""
    return trusted_stt_extra_with_source(event)


def trusted_audio_file_transcript(
    event,
    *,
    filename: str = "",
    source_kind: str = "",
    allow_single_file_fallback: bool = True,
) -> str:
    """Read a trusted external STT transcript string for an audio ``File`` attachment."""
    text, _ = trusted_audio_file_transcript_with_source(
        event,
        filename=filename,
        source_kind=source_kind,
        allow_single_file_fallback=allow_single_file_fallback,
    )
    return text
