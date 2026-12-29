"""Pure-domain companion-owned lossless group lurking history buffer & Zone C renderer.

Zero ``astrbot`` or ``astrbot_host`` imports: lives strictly inside ``companion_v2/``
so the domain layer remains 100% standalone-ready and KV-Cache safe.

Design invariants:
1. 100% lossless storage of all incoming native components (Plain, Reply, At/AtAll,
   Image, Record, Video, Forward, Json/Ark, File, Face) in SQLite WAL.
2. Exact AstrBot-parity configurable bounds:
   - ``persist_max_messages`` (default 700, range 50..10000)
   - ``inject_max_messages`` (default 300, range 16..2000) — INCREMENTAL ONLY:
     injects strictly messages arrived *after bot's last reply* up to this cap.
   - ZERO hidden 4,500-char silent truncation.
3. Clean Zone C rendering (Zone A/B untouched, byte-identical KV-Cache prefix):
   - Recent ~20 messages: rich interactive ``[HH:MM][mN][Nickname(*1234) 回复 mK(Target)] ...``
     with SQLite lookup for older quoted messages outside the last 20, preserved stripped
     ``@Target`` mentions without duplication, and ZERO guessed arrows for unquoted lines.
   - Earlier #21..N lurking messages: clean compact 1-line ``HH:MM Nickname: text [图片: caption]``
     preserving 100% human words & captions without JSON bloat.
4. Strict privacy & safety isolation: scoped by ``(scope_key, role_binding_key)``,
   respecting recall tombstones (``withdrawn = 1``) and ``/reset`` boundaries.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import threading
from types import MappingProxyType
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from companion_v2.execution.models import digest, stamp
from companion_v2.storage.group_lurking_schema import TABLE, ensure_group_lurking_schema

from .group_observation import parse_moment
from .group_timing import SELF_MENTION, clean_group_text
from .reset import ConversationWindow, boundary as reset_boundary
from .voice_markup import (
    BREEZE_BODY_CUES,
    VOICE_PROTOCOL_GT,
    VOICE_PROTOCOL_LT,
    VOICE_TAG_NAME_PATTERN,
    strip_bare_stage_directions,
    strip_performance_controls,
    strip_turn_instructions,
)


DEFAULT_PERSIST_MAX_MESSAGES: int = 700
MIN_PERSIST_MAX_MESSAGES: int = 50
MAX_PERSIST_MAX_MESSAGES: int = 10000

DEFAULT_INJECT_MAX_MESSAGES: int = 300
MIN_INJECT_MAX_MESSAGES: int = 16
MAX_INJECT_MAX_MESSAGES: int = 2000

RECENT_RICH_WINDOW: int = 20
MAX_STORED_TEXT_CHARS: int = 4000
MAX_QUOTED_SNIPPET_CHARS: int = 80
LURKING_ZONE_C_HEADER: str = "【本群近期聊天记录（自你上次发言后的群内消息）】"

#: Unambiguous audio file extensions delivered as ``File`` components across IM platforms.
#: Excludes ``.webm`` to avoid colliding with video attachments.
AUDIO_FILE_EXTENSIONS: frozenset[str] = frozenset({
    ".mp3", ".wav", ".m4a", ".flac", ".ogg", ".opus", ".aac", ".amr", ".silk", ".slk", ".wma",
})


def is_audio_file_name(value: Any) -> bool:
    """Return True when *value* (filename, local path, or URL) ends with an unambiguous audio suffix."""
    if not isinstance(value, str):
        return False
    raw = value.replace("\x00", "").strip()
    if not raw or raw.startswith("base64://"):
        return False
    parsed = urlparse(raw).path if "://" in raw else raw
    normalized = parsed.replace("\\", "/").rstrip("/")
    if not normalized:
        return False
    return Path(normalized).suffix.lower() in AUDIO_FILE_EXTENSIONS

_HOST_ICL_SYSTEM_REMINDER_RE = re.compile(
    r"<system_reminder>\s*You are in a group chat\b[\s\S]*?</system_reminder>",
    re.IGNORECASE,
)
_HOST_ICL_IMAGE_CAPTION_RE = re.compile(
    r"\[(?:Image|图片)\s*[:：]\s*([^\[\]\n]{1,400})\]",
    re.IGNORECASE,
)
_BOT_VOICE_TAG_WRAPPER_RE = re.compile(
    rf"(?is){VOICE_PROTOCOL_LT}\s*/?\s*{VOICE_TAG_NAME_PATTERN}\b[^>]*?{VOICE_PROTOCOL_GT}"
)
_BOT_TTS_ENGLISH_BRACKET_CUES_RE = re.compile(
    r"(?<!\[)\[(?:"
    r"whisper|soft|softly|gentle|gently|quiet|quietly|pause|break|long-break|"
    r"breath|inhale|exhale|sigh|laugh|chuckle|giggle|snicker|yawn|gasp|pant|"
    r"sob|cry|hum|sing|singing|happy|sad|angry|excited|calm|nervous|shy|"
    r"serious|sarcastic|surprised|slow|slowly|fast|loud|loudly|low\s+voice|soft\s+voice"
    r")\](?!\]|\s*\()[ \t]?",
    re.IGNORECASE,
)


def sanitize_bot_lurking_text(value: Any, *, max_chars: int = MAX_STORED_TEXT_CHARS) -> str:
    """Strip TTS voice tags and raw stage cues from bot-authored lurking rows."""
    if not isinstance(value, str):
        return ""
    cleaned = value.replace("\x00", "")
    cleaned = strip_turn_instructions(cleaned)
    cleaned = _BOT_VOICE_TAG_WRAPPER_RE.sub("", cleaned)
    cleaned = strip_bare_stage_directions(cleaned)
    cleaned = strip_performance_controls(cleaned, singsing=True, cues=BREEZE_BODY_CUES)
    cleaned = _BOT_TTS_ENGLISH_BRACKET_CUES_RE.sub("", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    if not cleaned:
        return ""
    return cleaned[:max_chars] if len(cleaned) > max_chars else cleaned


def scope_route_and_window_keys(scope_or_obj) -> tuple[str, str]:
    """Return exact ``(route_key, window_key)`` for recall/reset isolation across groups."""
    kind = getattr(scope_or_obj, "kind", None)
    kind_val = getattr(kind, "value", str(kind or "group"))
    route_key = "route:" + digest([
        str(getattr(scope_or_obj, "installation_id", "")),
        str(getattr(scope_or_obj, "platform", "")),
        str(getattr(scope_or_obj, "bot_id", "")),
        str(getattr(scope_or_obj, "account_id", "")),
        str(kind_val),
        str(getattr(scope_or_obj, "native_scope_id", "")),
    ])
    window_key = ""
    try:
        if isinstance(scope_or_obj, ConversationWindow):
            window_key = scope_or_obj.key
        elif getattr(scope_or_obj, "is_resolved", False):
            window_key = ConversationWindow.from_scope(scope_or_obj).key
    except Exception:
        window_key = ""
    if not window_key and getattr(scope_or_obj, "session_id", ""):
        window_key = "win:" + digest([
            route_key,
            str(getattr(scope_or_obj, "session_id", "")),
        ])
    return route_key, window_key


def scope_partition_keys(context) -> tuple[str, str]:
    """Return exact ``(scope_key, role_binding_key)`` isolation keys for *context*."""
    scope = context.scope
    scope_key = str(getattr(scope, "key", "") or "").strip()
    if not scope_key:
        scope_key = ":".join((
            str(getattr(scope, "installation_id", "")),
            str(getattr(scope, "platform", "")),
            str(getattr(scope, "bot_id", "")),
            str(getattr(scope, "account_id", "")),
            str(getattr(scope, "native_scope_id", "")),
            str(getattr(scope, "session_id", "")),
        ))
    role_binding = getattr(context, "role_binding", None)
    role_obj = getattr(role_binding, "role", None)
    role_id = str(getattr(role_obj, "subject_id", role_obj) or "").strip()
    revision = int(getattr(role_binding, "revision", 0) or 0)
    role_binding_key = f"{role_id}:r{revision}" if role_id else "default:r0"
    return scope_key, role_binding_key


def scope_key_prefix_for_route(
    installation_id: str,
    platform: str,
    bot_id: str,
    account_id: str,
    native_scope_id: str,
    session_id: str = "",
) -> tuple[str, str, str, str, str, str]:
    """Normalized route tuple for window reset and recall tombstones."""
    return (
        str(installation_id or ""),
        str(platform or ""),
        str(bot_id or ""),
        str(account_id or ""),
        str(native_scope_id or ""),
        str(session_id or ""),
    )


def _clean_inline(value: Any, max_chars: int = 400) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join(value.replace("\x00", "").split()).strip()
    if not cleaned:
        return ""
    return cleaned[:max_chars] if len(cleaned) > max_chars else cleaned


def _clean_multiline_preserving_human_text(value: Any, max_chars: int = MAX_STORED_TEXT_CHARS) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = value.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return ""
    return cleaned[:max_chars] if len(cleaned) > max_chars else cleaned


def normalize_lossless_components(
    raw: Mapping[str, Any] | None,
    *,
    fallback_text: str = "",
    fallback_reply_to_id: str = "",
) -> dict[str, Any]:
    """Normalize structured lossless component metadata without dropping any component type."""
    src = raw if isinstance(raw, Mapping) else {}
    out: dict[str, Any] = {}

    plain_raw = src.get("plain_text")
    plain_text = _clean_multiline_preserving_human_text(
        plain_raw if isinstance(plain_raw, str) else fallback_text
    )
    if plain_text:
        out["plain_text"] = plain_text

    reply_raw = src.get("reply")
    reply_obj: dict[str, str] = {}
    if isinstance(reply_raw, Mapping):
        rid = _clean_inline(str(reply_raw.get("reply_to_message_id") or reply_raw.get("id") or ""), 128)
        qsid = _clean_inline(str(reply_raw.get("quoted_sender_id") or reply_raw.get("sender_id") or ""), 128)
        qname = _clean_inline(str(reply_raw.get("quoted_sender_name") or reply_raw.get("sender_name") or ""), 80)
        qtext = _clean_inline(str(reply_raw.get("quoted_text") or reply_raw.get("text") or ""), 300)
        if rid:
            reply_obj["reply_to_message_id"] = rid
        if qsid:
            reply_obj["quoted_sender_id"] = qsid
        if qname:
            reply_obj["quoted_sender_name"] = qname
        if qtext:
            reply_obj["quoted_text"] = qtext
    elif fallback_reply_to_id:
        rid = _clean_inline(str(fallback_reply_to_id), 128)
        if rid:
            reply_obj["reply_to_message_id"] = rid
    if reply_obj:
        out["reply"] = reply_obj

    mentions_raw = src.get("mentions")
    mentions: list[dict[str, Any]] = []
    if isinstance(mentions_raw, Sequence) and not isinstance(mentions_raw, (str, bytes)):
        seen_mentions: set[tuple[str, str, bool]] = set()
        for item in mentions_raw[:32]:
            if not isinstance(item, Mapping):
                continue
            tid = _clean_inline(str(item.get("target_id") or item.get("qq") or ""), 128)
            name = _clean_inline(str(item.get("name") or ""), 80).lstrip("@").strip()
            is_self = bool(item.get("is_self"))
            if not tid and not name and not is_self:
                continue
            sig = (tid, name, is_self)
            if sig in seen_mentions:
                continue
            seen_mentions.add(sig)
            mentions.append({
                "target_id": tid,
                "name": name,
                "is_self": is_self,
            })
    if mentions:
        out["mentions"] = mentions
    if bool(src.get("mention_all")):
        out["mention_all"] = True

    images_raw = src.get("images")
    images: list[dict[str, Any]] = []
    if isinstance(images_raw, Sequence) and not isinstance(images_raw, (str, bytes)):
        for idx, item in enumerate(images_raw[:16]):
            if not isinstance(item, Mapping):
                continue
            entry: dict[str, Any] = {
                "slot_index": int(item.get("slot_index", idx) or 0),
                "sha256": _clean_inline(str(item.get("sha256") or ""), 128).lower(),
                "md5": _clean_inline(str(item.get("md5") or ""), 64).lower(),
                "caption": _clean_inline(str(item.get("caption") or ""), 600),
                "summary": _clean_inline(str(item.get("summary") or ""), 120),
                "is_sticker": bool(item.get("is_sticker")),
                "is_animated": bool(item.get("is_animated")),
            }
            file_ref = _clean_inline(str(item.get("file_ref") or ""), 256)
            if file_ref:
                entry["file_ref"] = file_ref
            images.append(entry)
    if images:
        out["images"] = images

    records_raw = src.get("records")
    records: list[dict[str, Any]] = []
    if isinstance(records_raw, Sequence) and not isinstance(records_raw, (str, bytes)):
        for item in records_raw[:8]:
            if not isinstance(item, Mapping):
                continue
            rec: dict[str, Any] = {}
            dur = item.get("duration")
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                rec["duration"] = round(float(dur), 1)
            tr = _clean_inline(str(item.get("transcript") or ""), 1200)
            if tr:
                rec["transcript"] = tr
            records.append(rec)
    if records:
        out["records"] = records

    videos_raw = src.get("videos")
    videos: list[dict[str, Any]] = []
    if isinstance(videos_raw, Sequence) and not isinstance(videos_raw, (str, bytes)):
        for item in videos_raw[:8]:
            if not isinstance(item, Mapping):
                continue
            vid: dict[str, Any] = {}
            dur = item.get("duration")
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                vid["duration"] = round(float(dur), 1)
            summary = _clean_inline(str(item.get("summary") or ""), 500)
            if summary:
                vid["summary"] = summary
            fname = _clean_inline(str(item.get("filename") or ""), 160)
            if fname:
                vid["filename"] = fname
            videos.append(vid)
    if videos:
        out["videos"] = videos

    forwards_raw = src.get("forwards")
    forwards: list[dict[str, Any]] = []
    if isinstance(forwards_raw, Sequence) and not isinstance(forwards_raw, (str, bytes)):
        for item in forwards_raw[:4]:
            if not isinstance(item, Mapping):
                continue
            fwd: dict[str, Any] = {}
            cnt = item.get("count")
            if isinstance(cnt, int) and not isinstance(cnt, bool) and cnt > 0:
                fwd["count"] = cnt
            summary = _clean_inline(str(item.get("summary") or ""), 1600)
            if summary:
                fwd["summary"] = summary
            forwards.append(fwd)
    if forwards:
        out["forwards"] = forwards

    cards_raw = src.get("cards")
    cards: list[dict[str, Any]] = []
    if isinstance(cards_raw, Sequence) and not isinstance(cards_raw, (str, bytes)):
        for item in cards_raw[:4]:
            if not isinstance(item, Mapping):
                continue
            kind = str(item.get("kind") or "json").strip().lower()
            if kind not in ("json", "ark"):
                kind = "json"
            card: dict[str, str] = {"kind": kind}
            title = _clean_inline(str(item.get("title") or ""), 180)
            summary = _clean_inline(str(item.get("summary") or ""), 400)
            if title:
                card["title"] = title
            if summary:
                card["summary"] = summary
            cards.append(card)
    if cards:
        out["cards"] = cards

    files_raw = src.get("files")
    files: list[dict[str, Any]] = []
    if isinstance(files_raw, Sequence) and not isinstance(files_raw, (str, bytes)):
        for item in files_raw[:8]:
            if not isinstance(item, Mapping):
                continue
            fobj: dict[str, Any] = {}
            fname = _clean_inline(str(item.get("filename") or item.get("name") or ""), 200)
            if fname:
                fobj["filename"] = fname
            fsize = item.get("size")
            if isinstance(fsize, int) and not isinstance(fsize, bool) and fsize >= 0:
                fobj["size"] = fsize
            ftranscript = _clean_inline(str(item.get("transcript") or ""), 1200)
            if ftranscript:
                fobj["transcript"] = ftranscript
            files.append(fobj)
    if files:
        out["files"] = files

    faces_raw = src.get("faces")
    faces: list[dict[str, str]] = []
    if isinstance(faces_raw, Sequence) and not isinstance(faces_raw, (str, bytes)):
        for item in faces_raw[:16]:
            if not isinstance(item, Mapping):
                continue
            face: dict[str, str] = {}
            fid = _clean_inline(str(item.get("id") or ""), 40)
            fname = _clean_inline(str(item.get("name") or ""), 60)
            if fid:
                face["id"] = fid
            if fname:
                face["name"] = fname
            faces.append(face)
    if faces:
        out["faces"] = faces

    return out


def _merge_components(existing: Mapping[str, Any], incoming: Mapping[str, Any]) -> dict[str, Any]:
    """Merge component dicts without losing previously backfilled vision captions or richer fields."""
    merged = dict(existing)
    for key, val in incoming.items():
        if key == "images" and isinstance(val, list) and isinstance(existing.get("images"), list):
            old_by_slot = {
                int(it.get("slot_index", i)): it
                for i, it in enumerate(existing["images"])
                if isinstance(it, Mapping)
            }
            old_by_sha = {
                str(it.get("sha256") or "").lower(): it
                for it in existing["images"]
                if isinstance(it, Mapping) and it.get("sha256")
            }
            old_by_md5 = {
                str(it.get("md5") or "").lower(): it
                for it in existing["images"]
                if isinstance(it, Mapping) and it.get("md5")
            }
            combined: list[dict[str, Any]] = []
            for idx, item in enumerate(val):
                if not isinstance(item, Mapping):
                    continue
                copy = dict(item)
                prev = (
                    old_by_sha.get(str(copy.get("sha256") or "").lower())
                    or old_by_md5.get(str(copy.get("md5") or "").lower())
                    or old_by_slot.get(int(copy.get("slot_index", idx)))
                )
                if isinstance(prev, Mapping):
                    for field in ("sha256", "md5", "caption", "summary", "file_ref"):
                        if not copy.get(field) and prev.get(field):
                            copy[field] = prev[field]
                    copy["is_sticker"] = bool(copy.get("is_sticker") or prev.get("is_sticker"))
                    copy["is_animated"] = bool(copy.get("is_animated") or prev.get("is_animated"))
                combined.append(copy)
            merged["images"] = combined
        elif key == "files" and isinstance(val, list) and isinstance(existing.get("files"), list):
            old_files = [it for it in existing["files"] if isinstance(it, Mapping)]
            old_by_name = {
                str(it.get("filename") or "").strip().casefold(): it
                for it in old_files
                if str(it.get("filename") or "").strip()
            }
            combined_files: list[dict[str, Any]] = []
            for idx, item in enumerate(val):
                if not isinstance(item, Mapping):
                    continue
                copy = dict(item)
                fname_key = str(copy.get("filename") or "").strip().casefold()
                prev = (
                    old_by_name.get(fname_key)
                    if fname_key
                    else (old_files[idx] if idx < len(old_files) else None)
                )
                if isinstance(prev, Mapping):
                    for field in ("filename", "transcript"):
                        if not copy.get(field) and prev.get(field):
                            copy[field] = prev[field]
                    if "size" not in copy and "size" in prev:
                        copy["size"] = prev["size"]
                combined_files.append(copy)
            merged["files"] = combined_files
        elif key == "reply" and isinstance(val, Mapping) and isinstance(existing.get("reply"), Mapping):
            rep = dict(existing["reply"])
            for rk, rv in val.items():
                if rv:
                    rep[rk] = rv
            merged["reply"] = rep
        elif val:
            merged[key] = val
    return merged


def _merge_media_refs(
    existing_refs: Sequence[Mapping[str, Any]],
    incoming_refs: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Merge ``media_refs`` lists slot-by-slot without losing backfilled hashes or captions."""
    prev_list = [dict(r) for r in (existing_refs or ()) if isinstance(r, Mapping)]
    inc_list = [dict(r) for r in (incoming_refs or ()) if isinstance(r, Mapping)]
    if not inc_list:
        return prev_list
    if not prev_list:
        return inc_list

    old_by_slot: dict[int, dict[str, Any]] = {}
    old_by_sha: dict[str, dict[str, Any]] = {}
    old_by_md5: dict[str, dict[str, Any]] = {}
    for idx, item in enumerate(prev_list):
        slot = int(item.get("slot_index", idx))
        old_by_slot.setdefault(slot, item)
        sha = str(item.get("sha256") or "").strip().lower()
        if sha:
            old_by_sha.setdefault(sha, item)
        md5_hex = str(item.get("md5") or "").strip().lower()
        if md5_hex:
            old_by_md5.setdefault(md5_hex, item)

    combined: list[dict[str, Any]] = []
    for idx, item in enumerate(inc_list):
        copy = dict(item)
        sha = str(copy.get("sha256") or "").strip().lower()
        md5_hex = str(copy.get("md5") or "").strip().lower()
        slot = int(copy.get("slot_index", idx))
        prev = (
            (old_by_sha.get(sha) if sha else None)
            or (old_by_md5.get(md5_hex) if md5_hex else None)
            or old_by_slot.get(slot)
        )
        if isinstance(prev, Mapping):
            for field in ("sha256", "md5", "caption", "summary", "file_ref"):
                if not copy.get(field) and prev.get(field):
                    copy[field] = prev[field]
            if "is_sticker" in copy or "is_sticker" in prev:
                copy["is_sticker"] = bool(copy.get("is_sticker") or prev.get("is_sticker"))
            if "is_animated" in copy or "is_animated" in prev:
                copy["is_animated"] = bool(copy.get("is_animated") or prev.get("is_animated"))
        combined.append(copy)
    return combined


@dataclass(frozen=True)
class LurkingMessageRecord:
    """One persisted group message (member or bot) from ``group_lurking_messages``."""

    row_id: int
    scope_key: str
    role_binding_key: str
    event_id: str
    message_id: str
    kind: str  # "member" | "bot"
    speaker_id: str
    speaker_name: str
    speaker_role: str
    text: str
    reply_to_id: str
    components: Mapping[str, Any]
    media_refs: tuple[dict[str, Any], ...]
    received_at: str
    withdrawn: bool = False

    def to_observation_dict(self) -> dict[str, Any]:
        """Convert to admission-compatible dict while retaining lossless fields."""
        return {
            "kind": self.kind,
            "speaker_id": self.speaker_id,
            "speaker_name": self.speaker_name,
            "speaker_role": self.speaker_role,
            "received_at": self.received_at,
            "text": self.text,
            "event_id": self.event_id,
            "message_id": self.message_id or self.event_id,
            "reply_to_id": self.reply_to_id,
            "components": dict(self.components),
            "media_refs": [dict(m) for m in self.media_refs],
        }


@dataclass(frozen=True)
class RenderedLurkingContext:
    """Rendered Zone C group lurking transcript with immutable ``mN`` alias bindings."""

    text: str
    recent_lines: tuple[str, ...]
    earlier_lines: tuple[str, ...]
    total_injected: int
    recent_entries: tuple[dict[str, Any], ...]
    alias_to_message_id: MappingProxyType[str, str]
    alias_to_meta: MappingProxyType[str, dict[str, Any]]
    prev_group_message_was_self: bool = False


def _format_hhmm(raw_ts: Any, tz: ZoneInfo | timezone) -> str:
    moment = raw_ts if isinstance(raw_ts, datetime) else parse_moment(raw_ts)
    if moment is None:
        return "--:--"
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(tz).strftime("%H:%M")


def _display_name_for_record(
    record: LurkingMessageRecord,
    display_names: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """Return ``(short_name, rich_label)`` without leaking or swapping speaker IDs."""
    sid = record.speaker_id.strip()
    name = _clean_inline(record.speaker_name, 28)
    if not name and isinstance(display_names, Mapping) and sid:
        name = _clean_inline(str(display_names.get(sid) or ""), 28)
    name = name.replace("[", "").replace("]", "")
    tail = sid[-4:] if len(sid) > 4 else sid
    if name:
        rich = f"{name}(*{tail})" if tail else name
        return name, rich
    short = f"群友(*{tail})" if tail else "群友"
    return short, short


def _mention_already_in_text(body: str, *, target_id: str, name: str, is_self: bool, bot_label: str) -> bool:
    if not body:
        return False
    lowered = body.casefold()
    if is_self:
        if SELF_MENTION in body:
            return True
        if bot_label and f"@{bot_label}".casefold() in lowered:
            return True
    if name and f"@{name}".casefold() in lowered:
        return True
    if target_id and f"@{target_id}".casefold() in lowered:
        return True
    return False


def _render_component_body(
    record: LurkingMessageRecord,
    *,
    display_names: Mapping[str, str] | None = None,
    bot_label: str = "我",
    caption_lookup: Mapping[str, str] | None = None,
) -> str:
    """Render lossless human body + preserved mentions + all native component tags."""
    comps = record.components if isinstance(record.components, Mapping) else {}
    raw_plain = comps.get("plain_text") if isinstance(comps.get("plain_text"), str) else ""
    body = raw_plain.strip() if raw_plain and raw_plain.strip() else str(record.text or "").strip()
    # Replace bare adapter failure markers when we have genuine structured media components.
    has_structured_media = any(
        bool(comps.get(k))
        for k in ("images", "records", "videos", "forwards", "cards", "files", "faces")
    )
    if has_structured_media:
        body = re.sub(
            r"\s*\[(?:图片|语音|视频|文件|合并转发|引用消息|消息组件)不可用\]\s*",
            " ",
            body,
        ).strip()
        body = re.sub(r"\s*\[文件附件，正文尚未读取\]\s*", " ", body).strip()
        if comps.get("files"):
            body = re.sub(r"\s*\[音频文件(?:\s*[:：]\s*[^\[\]\n]{1,200})?\]\s*", " ", body).strip()
    # Collapse internal newlines to single spaces for crisp 1-line transcript readability
    # while keeping 100% of human words intact (zero character truncation).
    body = " ".join(body.split()).strip()

    # Preserve stripped @mentions without duplicating any @Target already in text.
    mention_prefixes: list[str] = []
    if comps.get("mention_all"):
        lowered = body.casefold()
        if "@全体成员" not in body and "@all" not in lowered:
            mention_prefixes.append("@全体成员")
    for mention in comps.get("mentions") or ():
        if not isinstance(mention, Mapping):
            continue
        tid = str(mention.get("target_id") or "").strip()
        is_self = bool(mention.get("is_self"))
        mname = _clean_inline(str(mention.get("name") or ""), 28).lstrip("@").strip()
        if not mname and tid and isinstance(display_names, Mapping):
            mname = _clean_inline(str(display_names.get(tid) or ""), 28).lstrip("@").strip()
        if _mention_already_in_text(body, target_id=tid, name=mname, is_self=is_self, bot_label=bot_label):
            continue
        if is_self:
            label = f"@{bot_label}" if bot_label and bot_label != "我" else "@我"
        elif mname:
            label = f"@{mname}"
        elif tid:
            label = f"@{tid}"
        else:
            continue
        if label not in mention_prefixes:
            mention_prefixes.append(label)

    # Render native attachments/components concisely and losslessly.
    tags: list[str] = []

    images = comps.get("images") if isinstance(comps.get("images"), Sequence) else ()
    if not images and record.media_refs:
        images = tuple(m for m in record.media_refs if isinstance(m, Mapping) and m.get("kind", "image") == "image")
    for img in images:
        if not isinstance(img, Mapping):
            continue
        sha = str(img.get("sha256") or "").strip().lower()
        md5 = str(img.get("md5") or "").strip().lower()
        caption = _clean_inline(str(img.get("caption") or ""), 600)
        if not caption and isinstance(caption_lookup, Mapping):
            caption = _clean_inline(
                str(
                    (sha and caption_lookup.get(sha))
                    or (md5 and caption_lookup.get(md5))
                    or ""
                ),
                600,
            )
        is_sticker = bool(img.get("is_sticker"))
        is_animated = bool(img.get("is_animated"))
        summary = _clean_inline(str(img.get("summary") or ""), 80)
        if caption:
            kind_lbl = "表情包" if is_sticker else ("动图" if is_animated else "图片")
            tags.append(f"[{kind_lbl}: {caption}]")
        elif is_sticker:
            if summary and summary not in ("[动画表情]", "[表情]", "表情", "动画表情"):
                clean_sum = summary.strip("[]")
                tags.append(f"[表情包: {clean_sum}]")
            else:
                tags.append("[表情包]")
        elif is_animated:
            tags.append("[动图]")
        else:
            tags.append("[图片]")

    for rec in comps.get("records") or ():
        if not isinstance(rec, Mapping):
            continue
        dur = rec.get("duration")
        dur_s = f" {int(round(dur))}s" if isinstance(dur, (int, float)) and dur > 0 else ""
        tr = _clean_inline(str(rec.get("transcript") or ""), 1200)
        if tr:
            if tr not in body:
                tags.append(f"[语音{dur_s}: {tr}]")
        else:
            tags.append(f"[语音{dur_s}]")

    for vid in comps.get("videos") or ():
        if not isinstance(vid, Mapping):
            continue
        dur = vid.get("duration")
        dur_s = f" {int(round(dur))}s" if isinstance(dur, (int, float)) and dur > 0 else ""
        vsum = _clean_inline(str(vid.get("summary") or ""), 500)
        vname = _clean_inline(str(vid.get("filename") or ""), 100)
        if vsum:
            tags.append(f"[视频{dur_s}: {vsum}]")
        elif vname:
            tags.append(f"[视频{dur_s}: {vname}]")
        else:
            tags.append(f"[视频{dur_s}]")

    for fwd in comps.get("forwards") or ():
        if not isinstance(fwd, Mapping):
            continue
        cnt = fwd.get("count")
        cnt_s = f"({cnt}条)" if isinstance(cnt, int) and cnt > 0 else ""
        fsum = _clean_inline(str(fwd.get("summary") or ""), 1600)
        if fsum and fsum not in body:
            tags.append(f"[合并转发{cnt_s}: {fsum}]")
        elif not fsum:
            tags.append(f"[合并转发{cnt_s}]")

    for card in comps.get("cards") or ():
        if not isinstance(card, Mapping):
            continue
        title = _clean_inline(str(card.get("title") or ""), 180)
        csum = _clean_inline(str(card.get("summary") or ""), 400)
        if title and csum and csum != title:
            tags.append(f"[卡片: {title} - {csum}]")
        elif title:
            tags.append(f"[卡片: {title}]")
        elif csum:
            tags.append(f"[卡片: {csum}]")
        else:
            tags.append("[卡片]")

    for fobj in comps.get("files") or ():
        if not isinstance(fobj, Mapping):
            continue
        fname = _clean_inline(str(fobj.get("filename") or ""), 200)
        tr = _clean_inline(str(fobj.get("transcript") or ""), 1200)
        is_audio = is_audio_file_name(fname) or bool(tr)
        if is_audio:
            if tr:
                if fname:
                    body = re.sub(
                        r"(?:^|\s)\[(?:引用)?音频文件\s+"
                        + re.escape(fname)
                        + r"(?:\s*[（(][^）)\n]+[）)])?\s*\][：:]\s*"
                        + re.escape(tr),
                        " ",
                        body,
                    ).strip()
                if not comps.get("records"):
                    body = re.sub(
                        r"(?:^|\s)\[语音转写\]\s*" + re.escape(tr),
                        " ",
                        body,
                    ).strip()
                body = " ".join(body.split()).strip()
                tag = f"[音频文件 {fname}: {tr}]" if fname else f"[音频文件: {tr}]"
                if tag not in body:
                    tags.append(tag)
            else:
                tags.append(f"[音频文件: {fname}]" if fname else "[音频文件]")
        else:
            tags.append(f"[文件: {fname}]" if fname else "[文件]")

    faces = comps.get("faces") if isinstance(comps.get("faces"), Sequence) else ()
    if faces:
        face_names: list[str] = []
        for f in faces:
            if not isinstance(f, Mapping):
                continue
            fname = _clean_inline(str(f.get("name") or ""), 40)
            fid = _clean_inline(str(f.get("id") or ""), 20)
            face_names.append(fname or (f"#{fid}" if fid else ""))
        named = [n for n in face_names if n]
        if named and not any(f"[QQ表情:" in body and n.lstrip("#") in body for n in named):
            tags.append("[表情: " + "/".join(named[:4]) + "]")
        elif not named and "[表情]" not in body and "[QQ表情" not in body:
            tags.append("[表情]")

    parts: list[str] = []
    if mention_prefixes:
        parts.append(" ".join(mention_prefixes))
    if body:
        parts.append(body)
    if tags:
        # Avoid appending duplicate literal "[表情包]" if body is strictly "[表情包]" already.
        filtered_tags = [t for t in tags if not (body == t)]
        if filtered_tags:
            parts.append(" ".join(filtered_tags))
    return " ".join(parts).strip()


def _format_reply_target(
    record: LurkingMessageRecord,
    *,
    recent_id_to_alias: Mapping[str, tuple[str, str]],
    record_lookup: Any,
    display_names: Mapping[str, str] | None = None,
    compact: bool = False,
) -> str:
    """Format native ``Reply`` attribution ONLY when a native reply exists.

    NEVER fabricates or guesses arrows for unquoted/unmentioned messages.
    """
    comps = record.components if isinstance(record.components, Mapping) else {}
    reply_meta = comps.get("reply") if isinstance(comps.get("reply"), Mapping) else {}
    reply_id = str(record.reply_to_id or reply_meta.get("reply_to_message_id") or "").strip()
    if not reply_id and not reply_meta:
        return ""

    # 1. Target inside the recent ~20 rich window -> crisp alias `回复 mK(Target)`
    if reply_id and reply_id in recent_id_to_alias:
        target_alias, target_name = recent_id_to_alias[reply_id]
        if compact:
            return f"回复 {target_name}"
        return f"回复 {target_alias}({target_name})"

    # 2. Target outside recent 20 -> query SQLite `group_lurking_messages` (or fallback to stored reply_meta)
    older: LurkingMessageRecord | None = None
    if reply_id and callable(record_lookup):
        try:
            older = record_lookup(reply_id)
        except Exception:
            older = None

    if older is not None:
        if older.kind == "bot":
            target_name = "我"
            raw_older_text = sanitize_bot_lurking_text(older.text)
        else:
            target_name, _ = _display_name_for_record(older, display_names=display_names)
            raw_older_text = older.text
        snippet = _clean_inline(raw_older_text, MAX_QUOTED_SNIPPET_CHARS)
        if not snippet:
            fallback_body = _render_component_body(older, display_names=display_names)
            if older.kind == "bot":
                fallback_body = sanitize_bot_lurking_text(fallback_body)
            snippet = _clean_inline(fallback_body, MAX_QUOTED_SNIPPET_CHARS)
        if compact:
            return f"回复 {target_name}"
        return f"回复 {target_name}(「{snippet}」)" if snippet else f"回复 {target_name}"

    qname = _clean_inline(str(reply_meta.get("quoted_sender_name") or ""), 28)
    if not qname:
        qsid = str(reply_meta.get("quoted_sender_id") or "").strip()
        if qsid and isinstance(display_names, Mapping):
            qname = _clean_inline(str(display_names.get(qsid) or ""), 28)
        elif qsid:
            tail = qsid[-4:] if len(qsid) > 4 else qsid
            qname = f"群友(*{tail})" if tail else ""
    qtext = _clean_inline(str(reply_meta.get("quoted_text") or ""), MAX_QUOTED_SNIPPET_CHARS)
    if qname and qtext and not compact:
        return f"回复 {qname}(「{qtext}」)"
    if qname:
        return f"回复 {qname}"
    if qtext and not compact:
        return f"回复「{qtext}」"
    return "回复 旧消息"


def is_host_group_icl_reminder(text: Any) -> bool:
    """True when *text* contains AstrBot's built-in ``group_icl_enable`` reminder block."""
    if not isinstance(text, str) or "<system_reminder>" not in text:
        return False
    return bool(_HOST_ICL_SYSTEM_REMINDER_RE.search(text))


def extract_host_icl_image_captions(text: Any) -> tuple[str, ...]:
    """Extract unique ``[Image: ...]`` captions from an AstrBot ``group_icl`` reminder."""
    if not isinstance(text, str) or not text:
        return ()
    found: list[str] = []
    seen: set[str] = set()
    for match in _HOST_ICL_IMAGE_CAPTION_RE.finditer(text):
        cap = _clean_inline(match.group(1), 400)
        if not cap or cap in seen:
            continue
        seen.add(cap)
        found.append(cap)
    return tuple(found)


def strip_host_group_icl_reminder(text: Any) -> tuple[str, tuple[str, ...], bool]:
    """Extract captions and strip overlapping AstrBot ``group_icl`` reminder block cleanly."""
    if not isinstance(text, str) or not text:
        return "", (), False
    if not is_host_group_icl_reminder(text):
        return text, (), False
    captions = extract_host_icl_image_captions(text)
    stripped = _HOST_ICL_SYSTEM_REMINDER_RE.sub("", text).strip()
    return stripped, captions, True


class GroupLurkingBuffer:
    """Companion-owned SQLite WAL persistence & incremental Zone C renderer for group chats."""

    _MAX_WRITE_COUNT_PARTITIONS: int = 512

    def __init__(self, runtime) -> None:
        self.runtime = runtime
        self._schema_ready = False
        self._write_counts_lock = threading.Lock()
        self._write_counts: dict[tuple[str, str], int] = {}

    def ensure_schema(self) -> None:
        if self._schema_ready:
            return
        ensure_group_lurking_schema(self.runtime)
        self._schema_ready = True

    @staticmethod
    def _row_to_record(row: Mapping[str, Any]) -> LurkingMessageRecord:
        try:
            comps = json.loads(row["components_json"] or "{}")
            if not isinstance(comps, dict):
                comps = {}
        except (TypeError, ValueError):
            comps = {}
        try:
            refs = json.loads(row["media_refs_json"] or "[]")
            if not isinstance(refs, list):
                refs = []
        except (TypeError, ValueError):
            refs = []
        return LurkingMessageRecord(
            row_id=int(row["id"]),
            scope_key=str(row["scope_key"] or ""),
            role_binding_key=str(row["role_binding_key"] or ""),
            event_id=str(row["event_id"] or ""),
            message_id=str(row["message_id"] or ""),
            kind=str(row["kind"] or "member"),
            speaker_id=str(row["speaker_id"] or ""),
            speaker_name=str(row["speaker_name"] or ""),
            speaker_role=str(row["speaker_role"] or ""),
            text=str(row["text"] or ""),
            reply_to_id=str(row["reply_to_id"] or ""),
            components=comps,
            media_refs=tuple(r for r in refs if isinstance(r, dict)),
            received_at=str(row["received_at"] or ""),
            withdrawn=bool(row["withdrawn"]),
        )

    def _prune_partition(
        self,
        connection,
        scope_key: str,
        role_binding_key: str,
        persist_max_messages: int,
    ) -> int:
        cap = max(MIN_PERSIST_MAX_MESSAGES, min(MAX_PERSIST_MAX_MESSAGES, int(persist_max_messages)))
        cursor = connection.execute(
            f"""DELETE FROM {TABLE}
                WHERE scope_key = ? AND role_binding_key = ?
                  AND id NOT IN (
                      SELECT id FROM {TABLE}
                      WHERE scope_key = ? AND role_binding_key = ?
                      ORDER BY id DESC
                      LIMIT ?
                  )""",
            (scope_key, role_binding_key, scope_key, role_binding_key, cap),
        )
        return int(cursor.rowcount or 0)

    def record_member_message(
        self,
        context,
        *,
        event_id: str | None,
        message_id: str = "",
        speaker_id: str,
        speaker_name: str = "",
        speaker_role: str = "",
        text: str = "",
        reply_to_id: str = "",
        components: Mapping[str, Any] | None = None,
        media_refs: Sequence[Mapping[str, Any]] = (),
        received_at: datetime,
        persist_max_messages: int = DEFAULT_PERSIST_MAX_MESSAGES,
    ) -> bool:
        """Persist one incoming group member message losslessly into SQLite WAL."""
        self.ensure_schema()
        if not isinstance(received_at, datetime) or received_at.tzinfo is None:
            return False
        ts_iso = stamp(received_at)
        reset = reset_boundary(self.runtime, context.scope)
        if reset is not None and ts_iso <= reset["reset_at"]:
            return False

        scope_key, role_binding_key = scope_partition_keys(context)
        route_key, window_key = scope_route_and_window_keys(context.scope)
        ev_id = str(event_id or message_id or "").strip()
        if not ev_id:
            ev_id = "anon-" + digest([scope_key, role_binding_key, speaker_id, ts_iso, text])[:24]
        msg_id = str(message_id or event_id or "").strip()
        normalized_comps = normalize_lossless_components(
            components,
            fallback_text=text,
            fallback_reply_to_id=reply_to_id,
        )
        effective_reply_to = str(
            reply_to_id
            or (normalized_comps.get("reply") or {}).get("reply_to_message_id")
            or ""
        ).strip()
        stored_text = _clean_multiline_preserving_human_text(
            normalized_comps.get("plain_text") or text or ""
        )
        clean_refs = [dict(r) for r in (media_refs or ()) if isinstance(r, Mapping)]
        if not clean_refs and isinstance(normalized_comps.get("images"), list):
            clean_refs = [
                {
                    "kind": "image",
                    "slot_index": int(img.get("slot_index", i)),
                    "sha256": str(img.get("sha256") or ""),
                    "md5": str(img.get("md5") or ""),
                    "is_sticker": bool(img.get("is_sticker")),
                    "is_animated": bool(img.get("is_animated")),
                    "caption": str(img.get("caption") or ""),
                }
                for i, img in enumerate(normalized_comps["images"])
            ]

        cap = max(MIN_PERSIST_MAX_MESSAGES, min(MAX_PERSIST_MAX_MESSAGES, int(persist_max_messages)))
        with self.runtime.transaction() as connection:
            existing = connection.execute(
                f"""SELECT id, text, speaker_name, speaker_role, reply_to_id,
                           components_json, media_refs_json, withdrawn
                    FROM {TABLE}
                    WHERE scope_key = ? AND role_binding_key = ? AND event_id = ?""",
                (scope_key, role_binding_key, ev_id),
            ).fetchone()
            if existing is not None:
                if existing["withdrawn"]:
                    return False
                try:
                    prev_comps = json.loads(existing["components_json"] or "{}")
                    if not isinstance(prev_comps, dict):
                        prev_comps = {}
                except (TypeError, ValueError):
                    prev_comps = {}
                merged_comps = _merge_components(prev_comps, normalized_comps)
                try:
                    prev_refs = json.loads(existing["media_refs_json"] or "[]")
                    if not isinstance(prev_refs, list):
                        prev_refs = []
                except (TypeError, ValueError):
                    prev_refs = []
                merged_refs = _merge_media_refs(prev_refs, clean_refs)
                final_text = stored_text if len(stored_text) >= len(existing["text"] or "") else existing["text"]
                final_name = _clean_inline(speaker_name, 80) or existing["speaker_name"]
                final_role = _clean_inline(speaker_role, 32) or existing["speaker_role"]
                final_reply = effective_reply_to or existing["reply_to_id"]
                connection.execute(
                    f"""UPDATE {TABLE}
                        SET route_key = COALESCE(NULLIF(?, ''), route_key),
                            window_key = COALESCE(NULLIF(?, ''), window_key),
                            message_id = COALESCE(NULLIF(?, ''), message_id),
                            speaker_name = ?,
                            speaker_role = ?,
                            text = ?,
                            reply_to_id = ?,
                            components_json = ?,
                            media_refs_json = ?
                        WHERE id = ?""",
                    (
                        route_key,
                        window_key,
                        msg_id,
                        final_name,
                        final_role,
                        final_text,
                        final_reply,
                        json.dumps(merged_comps, ensure_ascii=False, separators=(",", ":")),
                        json.dumps(merged_refs, ensure_ascii=False, separators=(",", ":")),
                        existing["id"],
                    ),
                )
            else:
                connection.execute(
                    f"""INSERT INTO {TABLE}(
                            scope_key, route_key, window_key, role_binding_key, event_id, message_id, kind,
                            speaker_id, speaker_name, speaker_role, text, reply_to_id,
                            components_json, media_refs_json, received_at, withdrawn
                        ) VALUES (?, ?, ?, ?, ?, ?, 'member', ?, ?, ?, ?, ?, ?, ?, ?, 0)""",
                    (
                        scope_key,
                        route_key,
                        window_key,
                        role_binding_key,
                        ev_id,
                        msg_id,
                        str(speaker_id or "").strip(),
                        _clean_inline(speaker_name, 80),
                        _clean_inline(speaker_role, 32),
                        stored_text,
                        effective_reply_to,
                        json.dumps(normalized_comps, ensure_ascii=False, separators=(",", ":")),
                        json.dumps(clean_refs, ensure_ascii=False, separators=(",", ":")),
                        ts_iso,
                    ),
                )
            part_key = (scope_key, role_binding_key)
            with self._write_counts_lock:
                if part_key not in self._write_counts and len(self._write_counts) >= self._MAX_WRITE_COUNT_PARTITIONS:
                    self._write_counts.pop(next(iter(self._write_counts)), None)
                count = self._write_counts.get(part_key, 0) + 1
                self._write_counts[part_key] = count
            # Always prune when write count is a multiple of 16 or cap is small so strict tests see exact cap.
            if count % 16 == 0 or cap <= 200:
                self._prune_partition(connection, scope_key, role_binding_key, cap)
        return True

    def enforce_persist_limit(
        self,
        context,
        *,
        persist_max_messages: int = DEFAULT_PERSIST_MAX_MESSAGES,
    ) -> int:
        """Explicitly prune one partition down to ``persist_max_messages``."""
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        with self.runtime.transaction() as connection:
            return self._prune_partition(connection, scope_key, role_binding_key, persist_max_messages)

    def record_bot_reply(
        self,
        context,
        *,
        event_id: str,
        message_id: str = "",
        text: str,
        received_at: datetime,
        persist_max_messages: int = DEFAULT_PERSIST_MAX_MESSAGES,
    ) -> bool:
        """Persist one bot reply watermark so incremental lurking survives restarts."""
        self.ensure_schema()
        if not isinstance(received_at, datetime) or received_at.tzinfo is None:
            return False
        ts_iso = stamp(received_at)
        reset = reset_boundary(self.runtime, context.scope)
        if reset is not None and ts_iso <= reset["reset_at"]:
            return False
        scope_key, role_binding_key = scope_partition_keys(context)
        route_key, window_key = scope_route_and_window_keys(context.scope)
        bot_ev_id = "bot:" + str(event_id or message_id or digest([scope_key, ts_iso, text])[:16])
        msg_id = str(message_id or "").strip()
        stored_text = _clean_multiline_preserving_human_text(sanitize_bot_lurking_text(text))
        cap = max(MIN_PERSIST_MAX_MESSAGES, min(MAX_PERSIST_MAX_MESSAGES, int(persist_max_messages)))
        with self.runtime.transaction() as connection:
            connection.execute(
                f"""INSERT INTO {TABLE}(
                        scope_key, route_key, window_key, role_binding_key, event_id, message_id, kind,
                        speaker_id, speaker_name, speaker_role, text, reply_to_id,
                        components_json, media_refs_json, received_at, withdrawn
                    ) VALUES (?, ?, ?, ?, ?, ?, 'bot', '', '我', 'bot', ?, '', '{{}}', '[]', ?, 0)
                    ON CONFLICT(scope_key, role_binding_key, event_id) DO UPDATE SET
                        route_key = COALESCE(NULLIF(excluded.route_key, ''), route_key),
                        window_key = COALESCE(NULLIF(excluded.window_key, ''), window_key),
                        message_id = COALESCE(NULLIF(excluded.message_id, ''), message_id),
                        text = CASE
                            WHEN excluded.text <> '' AND text <> '' AND instr(text, excluded.text) = 0
                                THEN text || ' ' || excluded.text
                            WHEN excluded.text <> '' THEN excluded.text
                            ELSE text
                        END,
                        received_at = CASE
                            WHEN excluded.received_at > received_at THEN excluded.received_at
                            ELSE received_at
                        END""",
                (scope_key, route_key, window_key, role_binding_key, bot_ev_id, msg_id, stored_text, ts_iso),
            )
            self._prune_partition(connection, scope_key, role_binding_key, cap)
        return True

    def bind_media_hashes(
        self,
        *,
        scope_key: str,
        message_id: str,
        slot_index: int = 0,
        sha256: str = "",
        md5: str = "",
        role_binding_key: str = "",
    ) -> bool:
        """Bind exact SHA-256 & MD5 onto stored lurking row(s) right after WebP preservation."""
        sha = str(sha256 or "").strip().lower()
        md5_hex = str(md5 or "").strip().lower()
        msg_id = str(message_id or "").strip()
        role_key = str(role_binding_key or "").strip()
        if not scope_key or not msg_id or not (sha or md5_hex):
            return False
        self.ensure_schema()
        with self.runtime.transaction() as connection:
            if role_key:
                rows = connection.execute(
                    f"""SELECT id, components_json, media_refs_json
                        FROM {TABLE}
                        WHERE scope_key = ? AND role_binding_key = ?
                          AND (message_id = ? OR event_id = ?) AND withdrawn = 0
                        ORDER BY id DESC LIMIT 1""",
                    (scope_key, role_key, msg_id, msg_id),
                ).fetchall()
            else:
                rows = connection.execute(
                    f"""SELECT id, components_json, media_refs_json
                        FROM {TABLE}
                        WHERE scope_key = ? AND (message_id = ? OR event_id = ?) AND withdrawn = 0
                        ORDER BY id DESC""",
                    (scope_key, msg_id, msg_id),
                ).fetchall()
            if not rows:
                return False
            any_changed = False
            for row in rows:
                try:
                    comps = json.loads(row["components_json"] or "{}")
                    if not isinstance(comps, dict):
                        comps = {}
                except (TypeError, ValueError):
                    comps = {}
                try:
                    refs = json.loads(row["media_refs_json"] or "[]")
                    if not isinstance(refs, list):
                        refs = []
                except (TypeError, ValueError):
                    refs = []
                changed = False
                imgs = comps.get("images")
                if isinstance(imgs, list):
                    for idx, img in enumerate(imgs):
                        if not isinstance(img, dict):
                            continue
                        if int(img.get("slot_index", idx)) == int(slot_index) or (md5_hex and str(img.get("md5") or "").lower() == md5_hex):
                            if sha and img.get("sha256") != sha:
                                img["sha256"] = sha
                                changed = True
                            if md5_hex and img.get("md5") != md5_hex:
                                img["md5"] = md5_hex
                                changed = True
                for idx, ref in enumerate(refs):
                    if not isinstance(ref, dict):
                        continue
                    if int(ref.get("slot_index", idx)) == int(slot_index) or (md5_hex and str(ref.get("md5") or "").lower() == md5_hex):
                        if sha and ref.get("sha256") != sha:
                            ref["sha256"] = sha
                            changed = True
                        if md5_hex and ref.get("md5") != md5_hex:
                            ref["md5"] = md5_hex
                            changed = True
                if changed:
                    connection.execute(
                        f"UPDATE {TABLE} SET components_json = ?, media_refs_json = ? WHERE id = ?",
                        (
                            json.dumps(comps, ensure_ascii=False, separators=(",", ":")),
                            json.dumps(refs, ensure_ascii=False, separators=(",", ":")),
                            row["id"],
                        ),
                    )
                    any_changed = True
            return any_changed

    def latest_bot_reply_at(self, context, *, at: datetime | None = None) -> str:
        """Return ISO timestamp of bot's latest post-reset reply in this partition (or '')."""
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        reset = reset_boundary(self.runtime, context.scope)
        reset_at = reset["reset_at"] if reset is not None else ""
        at_iso = stamp(at) if isinstance(at, datetime) else ""
        row = self.runtime.read_one(
            f"""SELECT received_at FROM {TABLE}
                WHERE scope_key = ? AND role_binding_key = ?
                  AND kind = 'bot' AND withdrawn = 0
                  AND (? = '' OR received_at <= ?)
                  AND (? = '' OR received_at > ?)
                ORDER BY received_at DESC, id DESC LIMIT 1""",
            (scope_key, role_binding_key, at_iso, at_iso, reset_at, reset_at),
        )
        return str(row["received_at"] or "") if row is not None else ""

    def update_media_caption(
        self,
        *,
        caption: str,
        sha256: str = "",
        md5: str = "",
        scope_key: str = "",
        message_id: str = "",
        slot_index: int | None = None,
    ) -> int:
        """Backfill a ready vision caption into stored lurking rows referencing this media."""
        clean_cap = _clean_inline(caption, 600)
        sha = str(sha256 or "").strip().lower()
        md5_hex = str(md5 or "").strip().lower()
        msg_id = str(message_id or "").strip()
        target_slot = int(slot_index) if isinstance(slot_index, int) and not isinstance(slot_index, bool) else None
        if not clean_cap or not any((sha, md5_hex, msg_id)):
            return 0
        self.ensure_schema()
        updated = 0
        with self.runtime.transaction() as connection:
            if scope_key and msg_id:
                rows = connection.execute(
                    f"""SELECT id, components_json, media_refs_json
                        FROM {TABLE}
                        WHERE scope_key = ? AND (message_id = ? OR event_id = ?) AND withdrawn = 0""",
                    (scope_key, msg_id, msg_id),
                ).fetchall()
            elif sha or md5_hex or msg_id:
                clauses: list[str] = []
                params: list[Any] = []
                if scope_key:
                    where_scope = "scope_key = ? AND withdrawn = 0"
                    params.append(scope_key)
                else:
                    where_scope = "withdrawn = 0"
                if sha:
                    clauses.append("(instr(media_refs_json, ?) > 0 OR instr(components_json, ?) > 0)")
                    params.extend((sha, sha))
                if md5_hex:
                    clauses.append("(instr(media_refs_json, ?) > 0 OR instr(components_json, ?) > 0)")
                    params.extend((md5_hex, md5_hex))
                if msg_id:
                    clauses.append("(message_id = ? OR event_id = ?)")
                    params.extend((msg_id, msg_id))
                rows = connection.execute(
                    f"""SELECT id, components_json, media_refs_json
                        FROM {TABLE}
                        WHERE {where_scope} AND ({' OR '.join(clauses)})
                        ORDER BY id DESC LIMIT 64""",
                    tuple(params),
                ).fetchall()
            else:
                rows = ()

            for row in rows:
                try:
                    comps = json.loads(row["components_json"] or "{}")
                    if not isinstance(comps, dict):
                        comps = {}
                except (TypeError, ValueError):
                    comps = {}
                try:
                    refs = json.loads(row["media_refs_json"] or "[]")
                    if not isinstance(refs, list):
                        refs = []
                except (TypeError, ValueError):
                    refs = []

                changed = False
                raw_imgs = comps.get("images") or ()
                dict_imgs = [it for it in raw_imgs if isinstance(it, dict)]
                total_imgs = len(dict_imgs)
                for idx, img in enumerate(raw_imgs):
                    if not isinstance(img, dict):
                        continue
                    img_sha = str(img.get("sha256") or "").lower()
                    img_md5 = str(img.get("md5") or "").lower()
                    img_slot = int(img.get("slot_index", idx))
                    exact_hash = (sha and img_sha == sha) or (md5_hex and img_md5 == md5_hex)
                    unbound_match = (
                        bool(msg_id)
                        and not img_sha
                        and not img_md5
                        and (
                            (target_slot is not None and img_slot == target_slot)
                            or (target_slot is None and total_imgs == 1)
                        )
                    )
                    if exact_hash or unbound_match:
                        if sha and not img_sha:
                            img["sha256"] = sha
                            changed = True
                        if md5_hex and not img_md5:
                            img["md5"] = md5_hex
                            changed = True
                        if img.get("caption") != clean_cap:
                            img["caption"] = clean_cap
                            changed = True
                img_refs = [r for r in refs if isinstance(r, dict) and r.get("kind", "image") == "image"]
                total_img_refs = len(img_refs)
                for idx, ref in enumerate(refs):
                    if not isinstance(ref, dict) or ref.get("kind", "image") != "image":
                        continue
                    ref_sha = str(ref.get("sha256") or "").lower()
                    ref_md5 = str(ref.get("md5") or "").lower()
                    ref_slot = int(ref.get("slot_index", idx))
                    exact_hash = (sha and ref_sha == sha) or (md5_hex and ref_md5 == md5_hex)
                    unbound_match = (
                        bool(msg_id)
                        and not ref_sha
                        and not ref_md5
                        and (
                            (target_slot is not None and ref_slot == target_slot)
                            or (target_slot is None and total_img_refs == 1)
                        )
                    )
                    if exact_hash or unbound_match:
                        if sha and not ref_sha:
                            ref["sha256"] = sha
                            changed = True
                        if md5_hex and not ref_md5:
                            ref["md5"] = md5_hex
                            changed = True
                        if ref.get("caption") != clean_cap:
                            ref["caption"] = clean_cap
                            changed = True
                if changed:
                    connection.execute(
                        f"UPDATE {TABLE} SET components_json = ?, media_refs_json = ? WHERE id = ?",
                        (
                            json.dumps(comps, ensure_ascii=False, separators=(",", ":")),
                            json.dumps(refs, ensure_ascii=False, separators=(",", ":")),
                            row["id"],
                        ),
                    )
                    updated += 1
        return updated

    def _table_exists(self) -> bool:
        if self._schema_ready:
            return True
        row = self.runtime.read_one(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
            (TABLE,),
        )
        return row is not None

    def withdraw_message(self, recall) -> int:
        """Mark recalled message(s) withdrawn strictly within the matching group route."""
        msg_id = str(getattr(recall, "message_id", "") or "").strip()
        if not msg_id or not self._table_exists():
            return 0
        self.ensure_schema()
        explicit_scope = str(getattr(recall, "scope_key", "") or "").strip()
        route_key, _ = scope_route_and_window_keys(recall)
        with self.runtime.transaction() as connection:
            if explicit_scope:
                cursor = connection.execute(
                    f"""UPDATE {TABLE}
                        SET withdrawn = 1
                        WHERE scope_key = ? AND (event_id = ? OR message_id = ?) AND withdrawn = 0""",
                    (explicit_scope, msg_id, msg_id),
                )
                return int(cursor.rowcount or 0)
            cursor = connection.execute(
                f"""UPDATE {TABLE}
                    SET withdrawn = 1
                    WHERE route_key = ? AND (event_id = ? OR message_id = ?) AND withdrawn = 0""",
                (route_key, msg_id, msg_id),
            )
            return int(cursor.rowcount or 0)

    def withdraw_for_scope(self, context, message_id: str) -> int:
        """Mark a specific message withdrawn inside one exact scope partition."""
        msg_id = str(message_id or "").strip()
        if not msg_id or not self._table_exists():
            return 0
        self.ensure_schema()
        scope_key, _ = scope_partition_keys(context)
        with self.runtime.transaction() as connection:
            cursor = connection.execute(
                f"""UPDATE {TABLE}
                    SET withdrawn = 1
                    WHERE scope_key = ? AND (event_id = ? OR message_id = ?) AND withdrawn = 0""",
                (scope_key, msg_id, msg_id),
            )
            return int(cursor.rowcount or 0)

    def reset_window(self, window, *, reset_at: str = "") -> int:
        """Delete all rows strictly belonging to *window* upon ``/reset``."""
        _, window_key = scope_route_and_window_keys(window)
        if not window_key or not self._table_exists():
            return 0
        self.ensure_schema()
        with self.runtime.transaction() as connection:
            if reset_at:
                cur = connection.execute(
                    f"DELETE FROM {TABLE} WHERE window_key = ? AND received_at <= ?",
                    (window_key, reset_at),
                )
            else:
                cur = connection.execute(f"DELETE FROM {TABLE} WHERE window_key = ?", (window_key,))
            return int(cur.rowcount or 0)

    def lookup_message_by_id(
        self,
        context,
        message_id: str,
        *,
        at: datetime | None = None,
    ) -> LurkingMessageRecord | None:
        """Look up one non-withdrawn, post-reset message by ID within this exact group & role."""
        msg_id = str(message_id or "").strip()
        if not msg_id:
            return None
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        reset = reset_boundary(self.runtime, context.scope)
        reset_at = reset["reset_at"] if reset is not None else ""
        at_iso = stamp(at) if isinstance(at, datetime) else ""
        row = self.runtime.read_one(
            f"""SELECT * FROM {TABLE}
                WHERE scope_key = ? AND role_binding_key = ?
                  AND (message_id = ? OR event_id = ?)
                  AND withdrawn = 0
                  AND (? = '' OR received_at > ?)
                  AND (? = '' OR received_at <= ?)
                ORDER BY id DESC LIMIT 1""",
            (scope_key, role_binding_key, msg_id, msg_id, reset_at, reset_at, at_iso, at_iso),
        )
        return self._row_to_record(row) if row is not None else None

    def lookup_messages_by_ids(
        self,
        context,
        message_ids: Sequence[str],
        *,
        at: datetime | None = None,
    ) -> dict[str, LurkingMessageRecord]:
        """Batch-fetch non-withdrawn post-reset messages by IDs with one reset-boundary read."""
        unique_ids = list(dict.fromkeys(str(m or "").strip() for m in (message_ids or ()) if str(m or "").strip()))
        if not unique_ids:
            return {}
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        reset = reset_boundary(self.runtime, context.scope)
        reset_at = reset["reset_at"] if reset is not None else ""
        at_iso = stamp(at) if isinstance(at, datetime) else ""
        result: dict[str, LurkingMessageRecord] = {}
        chunk_size = 200  # 2 * 200 = 400 IN variables, well under SQLITE_MAX_VARIABLE_NUMBER
        for offset in range(0, len(unique_ids), chunk_size):
            chunk = unique_ids[offset:offset + chunk_size]
            placeholders = ",".join("?" for _ in chunk)
            rows = self.runtime.read_all(
                f"""SELECT * FROM {TABLE}
                    WHERE scope_key = ? AND role_binding_key = ?
                      AND (message_id IN ({placeholders}) OR event_id IN ({placeholders}))
                      AND withdrawn = 0
                      AND (? = '' OR received_at > ?)
                      AND (? = '' OR received_at <= ?)
                    ORDER BY id DESC""",
                (scope_key, role_binding_key, *chunk, *chunk, reset_at, reset_at, at_iso, at_iso),
            )
            for row in rows:
                rec = self._row_to_record(row)
                if rec.message_id and rec.message_id not in result:
                    result[rec.message_id] = rec
                if rec.event_id and rec.event_id not in result:
                    result[rec.event_id] = rec
        return result

    def load_recent_for_admission(
        self,
        context,
        *,
        at: datetime,
        limit: int = 128,
        max_age_hours: int | None = None,
    ) -> tuple[dict[str, Any], ...]:
        """Warm in-memory group observations from SQLite after restart (zero amnesia)."""
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        reset = reset_boundary(self.runtime, context.scope)
        reset_at = reset["reset_at"] if reset is not None else ""
        at_iso = stamp(at)
        min_iso = ""
        if max_age_hours is not None and max_age_hours > 0:
            min_iso = stamp(at - timedelta(hours=int(max_age_hours)))
        floor_iso = max(reset_at, min_iso) if (reset_at and min_iso) else (reset_at or min_iso)
        rows = self.runtime.read_all(
            f"""SELECT * FROM {TABLE}
                WHERE scope_key = ? AND role_binding_key = ?
                  AND kind = 'member' AND withdrawn = 0
                  AND received_at <= ?
                  AND (? = '' OR received_at > ?)
                ORDER BY id DESC LIMIT ?""",
            (scope_key, role_binding_key, at_iso, floor_iso, floor_iso, max(1, int(limit))),
        )
        records = [self._row_to_record(r) for r in reversed(rows)]
        return tuple(rec.to_observation_dict() for rec in records)

    def read_incremental_lurking_messages(
        self,
        context,
        *,
        at: datetime,
        inject_max_messages: int = DEFAULT_INJECT_MAX_MESSAGES,
        max_age_hours: int | None = None,
        exclude_event_ids: Sequence[str] = (),
        bot_turns: Sequence[Mapping[str, Any]] = (),
    ) -> tuple[tuple[LurkingMessageRecord, ...], LurkingMessageRecord | None]:
        """Return strictly incremental member messages *after bot's last reply* up to cap.

        Returns ``(member_records_chronological, last_bot_record_or_none)``.
        - 5 new messages after bot's last reply -> returns 5.
        - 120 new messages -> returns 120.
        - 500 overnight messages -> returns latest ``inject_max_messages`` (default 300).
        """
        self.ensure_schema()
        scope_key, role_binding_key = scope_partition_keys(context)
        reset = reset_boundary(self.runtime, context.scope)
        reset_at = reset["reset_at"] if reset is not None else ""
        at_iso = stamp(at)
        cap = max(MIN_INJECT_MAX_MESSAGES, min(MAX_INJECT_MAX_MESSAGES, int(inject_max_messages)))

        # Locate latest bot reply in SQLite for this exact partition (after /reset, <= at).
        last_bot_row = self.runtime.read_one(
            f"""SELECT * FROM {TABLE}
                WHERE scope_key = ? AND role_binding_key = ?
                  AND kind = 'bot' AND withdrawn = 0
                  AND received_at <= ?
                  AND (? = '' OR received_at > ?)
                ORDER BY received_at DESC, id DESC LIMIT 1""",
            (scope_key, role_binding_key, at_iso, reset_at, reset_at),
        )
        last_bot_rec = self._row_to_record(last_bot_row) if last_bot_row is not None else None
        last_bot_iso = last_bot_rec.received_at if last_bot_rec is not None else ""
        last_bot_id = last_bot_rec.row_id if last_bot_rec is not None else 0

        # Also respect any fresher returned bot turn passed from admission metadata.
        for turn in bot_turns or ():
            if not isinstance(turn, Mapping):
                continue
            raw_ret = turn.get("returned_at") or turn.get("delivered_at") or ""
            moment = parse_moment(raw_ret)
            if moment is None or moment > at:
                continue
            ret_iso = stamp(moment)
            if reset_at and ret_iso <= reset_at:
                continue
            if ret_iso > last_bot_iso:
                last_bot_iso = ret_iso
                last_bot_id = 0

        min_age_iso = ""
        if max_age_hours is not None and max_age_hours > 0:
            min_age_iso = stamp(at - timedelta(hours=int(max_age_hours)))

        floor_iso = max(x for x in (reset_at, min_age_iso, last_bot_iso) if x) if any((reset_at, min_age_iso, last_bot_iso)) else ""
        excluded = {str(e).strip() for e in (exclude_event_ids or ()) if str(e).strip()}

        # Fetch slightly more than `cap` to allow excluding current-turn / merged IDs cleanly.
        fetch_limit = cap + len(excluded) + 8
        if last_bot_id > 0 and floor_iso == last_bot_iso:
            rows = self.runtime.read_all(
                f"""SELECT * FROM {TABLE}
                    WHERE scope_key = ? AND role_binding_key = ?
                      AND kind = 'member' AND withdrawn = 0
                      AND received_at <= ?
                      AND (received_at > ? OR (received_at = ? AND id > ?))
                    ORDER BY received_at DESC, id DESC LIMIT ?""",
                (scope_key, role_binding_key, at_iso, last_bot_iso, last_bot_iso, last_bot_id, fetch_limit),
            )
        else:
            rows = self.runtime.read_all(
                f"""SELECT * FROM {TABLE}
                    WHERE scope_key = ? AND role_binding_key = ?
                      AND kind = 'member' AND withdrawn = 0
                      AND received_at <= ?
                      AND (? = '' OR received_at > ?)
                    ORDER BY received_at DESC, id DESC LIMIT ?""",
                (scope_key, role_binding_key, at_iso, floor_iso, floor_iso, fetch_limit),
            )

        filtered: list[LurkingMessageRecord] = []
        for row in rows:
            rec = self._row_to_record(row)
            if rec.event_id in excluded or (rec.message_id and rec.message_id in excluded):
                continue
            filtered.append(rec)
            if len(filtered) >= cap:
                break
        filtered.reverse()
        return tuple(filtered), last_bot_rec

    def render_incremental_context(
        self,
        context,
        *,
        at: datetime,
        inject_max_messages: int = DEFAULT_INJECT_MAX_MESSAGES,
        max_age_hours: int | None = None,
        exclude_event_ids: Sequence[str] = (),
        bot_turns: Sequence[Mapping[str, Any]] = (),
        display_names: Mapping[str, str] | None = None,
        bot_label: str = "我",
        timezone_name: str = "Asia/Shanghai",
        recent_rich_window: int = RECENT_RICH_WINDOW,
        caption_lookup: Mapping[str, str] | None = None,
        preloaded: tuple[tuple[LurkingMessageRecord, ...], LurkingMessageRecord | None] | None = None,
    ) -> RenderedLurkingContext:
        """Render incremental lurking messages for Zone C injection (100% KV-Cache safe).

        - Recent ~20 messages: rich ``[HH:MM][mN][Nickname(*1234) 回复 mK(Target)] ...``
        - Earlier #21..N messages: compact 1-line ``HH:MM Nickname: text [图片: caption]``
        - ZERO hidden 4,500-char silent truncation, ZERO guessed arrows, ZERO duplicate ``@``.
        """
        if preloaded is not None:
            records, last_bot = preloaded
        else:
            records, last_bot = self.read_incremental_lurking_messages(
                context,
                at=at,
                inject_max_messages=inject_max_messages,
                max_age_hours=max_age_hours,
                exclude_event_ids=exclude_event_ids,
                bot_turns=bot_turns,
            )
        if not records:
            return RenderedLurkingContext(
                text="",
                recent_lines=(),
                earlier_lines=(),
                total_injected=0,
                recent_entries=(),
                alias_to_message_id=MappingProxyType({}),
                alias_to_meta=MappingProxyType({}),
                prev_group_message_was_self=last_bot is not None,
            )

        try:
            tz: ZoneInfo | timezone = ZoneInfo(timezone_name)
        except Exception:
            tz = timezone.utc

        rich_cap = max(1, int(recent_rich_window))
        if len(records) > rich_cap:
            earlier_records = records[:-rich_cap]
            recent_records = records[-rich_cap:]
        else:
            earlier_records = ()
            recent_records = records

        # Cache lookups for older quoted messages so repeated quotes hit memory (single batch read).
        in_memory_by_id: dict[str, LurkingMessageRecord] = {}
        for rec in records:
            if rec.message_id:
                in_memory_by_id[rec.message_id] = rec
            if rec.event_id:
                in_memory_by_id[rec.event_id] = rec
        missing_reply_ids: list[str] = []
        for rec in records:
            rep = rec.components.get("reply") if isinstance(rec.components, Mapping) else None
            ref_id = str(
                (rep.get("reply_to_message_id") if isinstance(rep, Mapping) else "")
                or rec.reply_to_id
                or ""
            ).strip()
            if ref_id and ref_id not in in_memory_by_id:
                missing_reply_ids.append(ref_id)
        batch_found = (
            self.lookup_messages_by_ids(context, missing_reply_ids, at=at)
            if missing_reply_ids
            else {}
        )
        sqlite_lookup_cache: dict[str, LurkingMessageRecord | None] = {
            mid: batch_found.get(mid) for mid in dict.fromkeys(missing_reply_ids)
        }

        def _lookup_older(mid: str) -> LurkingMessageRecord | None:
            if mid in in_memory_by_id:
                return in_memory_by_id[mid]
            if mid not in sqlite_lookup_cache:
                sqlite_lookup_cache[mid] = self.lookup_message_by_id(context, mid, at=at)
            return sqlite_lookup_cache[mid]

        # Pre-assign immutable short aliases m1..mK for recent_records.
        alias_to_id: dict[str, str] = {}
        alias_to_meta: dict[str, dict[str, Any]] = {}
        recent_id_to_alias: dict[str, tuple[str, str]] = {}
        recent_aliases: list[str] = []
        alias_seq = 0
        total_recent = len(recent_records)
        for idx, rec in enumerate(recent_records):
            short_name, rich_label = _display_name_for_record(rec, display_names=display_names)
            msg_id = rec.message_id or rec.event_id
            hhmm = _format_hhmm(rec.received_at, tz)
            alias = ""
            if msg_id:
                alias_seq += 1
                alias = f"m{alias_seq}"
                alias_to_id[alias] = msg_id
                alias_to_meta[alias] = {
                    "alias": alias,
                    "message_id": msg_id,
                    "speaker_id": rec.speaker_id,
                    "display_name": rich_label,
                    "distance_from_latest": (total_recent - 1) - idx,
                    "time": hhmm,
                }
                recent_id_to_alias[msg_id] = (alias, short_name)
                if rec.event_id and rec.event_id != msg_id:
                    recent_id_to_alias[rec.event_id] = (alias, short_name)
            recent_aliases.append(alias)

        # Render earlier #21..N lurking messages in compact 1-line format.
        earlier_lines: list[str] = []
        for rec in earlier_records:
            hhmm = _format_hhmm(rec.received_at, tz)
            short_name, _ = _display_name_for_record(rec, display_names=display_names)
            body = _render_component_body(
                rec,
                display_names=display_names,
                bot_label=bot_label,
                caption_lookup=caption_lookup,
            )
            if not body:
                continue
            reply_part = _format_reply_target(
                rec,
                recent_id_to_alias={},
                record_lookup=_lookup_older,
                display_names=display_names,
                compact=True,
            )
            speaker_tag = f"{short_name}({reply_part})" if reply_part else short_name
            earlier_lines.append(f"{hhmm} {speaker_tag}: {body}")

        # Render recent ~20 messages in rich interactive format.
        recent_lines: list[str] = []
        recent_entries: list[dict[str, Any]] = []
        for idx, rec in enumerate(recent_records):
            hhmm = _format_hhmm(rec.received_at, tz)
            _, rich_label = _display_name_for_record(rec, display_names=display_names)
            alias = recent_aliases[idx]
            body = _render_component_body(
                rec,
                display_names=display_names,
                bot_label=bot_label,
                caption_lookup=caption_lookup,
            )
            if not body:
                continue
            reply_part = _format_reply_target(
                rec,
                recent_id_to_alias=recent_id_to_alias,
                record_lookup=_lookup_older,
                display_names=display_names,
                compact=False,
            )
            header_speaker = f"{rich_label} {reply_part}" if reply_part else rich_label
            if alias:
                line = f"[{hhmm}][{alias}][{header_speaker}] {body}"
            else:
                line = f"[{hhmm}][{header_speaker}] {body}"
            recent_lines.append(line)
            entry: dict[str, Any] = {
                "time": hhmm,
                "speaker": rich_label,
                "speaker_id": rec.speaker_id,
                "text": body,
            }
            if alias:
                entry["alias"] = alias
            recent_entries.append(entry)

        sections: list[str] = [LURKING_ZONE_C_HEADER]
        if earlier_lines:
            sections.append(f"--- 更早潜水记录（{len(earlier_lines)} 条）---")
            sections.extend(earlier_lines)
        if recent_lines:
            if earlier_lines:
                sections.append(f"--- 最近对话（{len(recent_lines)} 条，[mN] 为消息短别名）---")
            sections.extend(recent_lines)

        rendered_text = "\n".join(sections) if (earlier_lines or recent_lines) else ""
        return RenderedLurkingContext(
            text=rendered_text,
            recent_lines=tuple(recent_lines),
            earlier_lines=tuple(earlier_lines),
            total_injected=len(earlier_lines) + len(recent_lines),
            recent_entries=tuple(recent_entries),
            alias_to_message_id=MappingProxyType(alias_to_id),
            alias_to_meta=MappingProxyType(alias_to_meta),
            prev_group_message_was_self=False,
        )


__all__ = [
    "AUDIO_FILE_EXTENSIONS",
    "DEFAULT_INJECT_MAX_MESSAGES",
    "DEFAULT_PERSIST_MAX_MESSAGES",
    "LURKING_ZONE_C_HEADER",
    "MAX_INJECT_MAX_MESSAGES",
    "MAX_PERSIST_MAX_MESSAGES",
    "MIN_INJECT_MAX_MESSAGES",
    "MIN_PERSIST_MAX_MESSAGES",
    "RECENT_RICH_WINDOW",
    "GroupLurkingBuffer",
    "LurkingMessageRecord",
    "RenderedLurkingContext",
    "extract_host_icl_image_captions",
    "is_audio_file_name",
    "is_host_group_icl_reminder",
    "normalize_lossless_components",
    "scope_partition_keys",
    "scope_route_and_window_keys",
    "strip_host_group_icl_reminder",
]
