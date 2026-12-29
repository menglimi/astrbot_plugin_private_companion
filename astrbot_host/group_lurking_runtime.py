"""Thin AstrBot host adapter for lossless group lurking component extraction and
AstrBot ``group_icl`` overlap deduplication in Zone C.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from companion_v2.adapters.astrbot.group_mentions import bot_mention_ids, component_kind
from companion_v2.adapters.astrbot.voice_stt import (
    is_audio_file_name,
    trusted_audio_file_transcript,
    trusted_record_stt_transcript,
)
from companion_v2.conversation.group_lurking_buffer import (
    LURKING_ZONE_C_HEADER,
    is_host_group_icl_reminder,
    strip_host_group_icl_reminder,
)

LURKING_CONTEXT_EXTRA = "_companion_v2_group_lurking_context"


def _safe_str(value: Any, limit: int = 400) -> str:
    if value is None:
        return ""
    text = str(value).replace("\x00", "").strip()
    return text[:limit] if len(text) > limit else text


def _safe_file_basename(raw_value: Any) -> str:
    raw_str = _safe_str(raw_value, 400)
    if not raw_str:
        return ""
    candidate = urlparse(raw_str).path if "://" in raw_str else raw_str
    candidate = candidate.replace("\\", "/").rstrip("/")
    if not candidate:
        return ""
    try:
        return Path(candidate).name[:200]
    except Exception:
        return candidate.rsplit("/", 1)[-1][:160]


def _extract_card_title_summary(raw_data: Any) -> tuple[str, str]:
    """Extract readable ``(title, summary)`` from OneBot/AstrBot JSON or Ark card payloads."""
    doc: Any = None
    if isinstance(raw_data, Mapping):
        doc = raw_data
    elif isinstance(raw_data, str) and raw_data.strip():
        try:
            doc = json.loads(raw_data)
        except (TypeError, ValueError):
            return "", _safe_str(raw_data, 180)
    if not isinstance(doc, Mapping):
        return "", ""
    prompt = _safe_str(doc.get("prompt") or doc.get("desc"), 180)
    meta = doc.get("meta")
    title = ""
    desc = ""
    if isinstance(meta, Mapping):
        for val in meta.values():
            if isinstance(val, Mapping):
                if not title:
                    title = _safe_str(val.get("title") or val.get("tag") or val.get("desc"), 160)
                if not desc:
                    desc = _safe_str(val.get("desc") or val.get("preview") or val.get("qqdocurl"), 240)
                if title and desc:
                    break
    if not title:
        title = prompt
    if not desc or desc == title:
        desc = prompt if prompt and prompt != title else ""
    return title, desc


def extract_sender_identity(event: Any) -> tuple[str, str]:
    """Extract ``(speaker_name, speaker_role)`` from an inbound group event."""
    msg_obj = getattr(event, "message_obj", None)
    raw = getattr(msg_obj, "raw_message", None)
    name = ""
    role = ""
    if isinstance(raw, Mapping):
        sender = raw.get("sender")
        if isinstance(sender, Mapping):
            name = _safe_str(sender.get("card") or sender.get("nickname") or "", 80)
            role = _safe_str(sender.get("role") or "", 32)
    if not name:
        getter = getattr(event, "get_sender_name", None)
        if callable(getter):
            try:
                name = _safe_str(getter(), 80)
            except Exception:
                name = ""
    if not name:
        sender_obj = getattr(msg_obj, "sender", None)
        name = _safe_str(getattr(sender_obj, "nickname", "") or getattr(sender_obj, "card", ""), 80)
    return name, role


def extract_lossless_group_components(
    event: Any,
    account_id: str,
    *,
    parsed_forwards: Mapping[str, Any] | None = None,
    display_names: Mapping[str, str] | None = None,
    image_collector: Callable[..., Any] | None = None,
) -> tuple[dict[str, Any], tuple[Any, ...]]:
    """Extract 100% lossless structured native components from an AstrBot/OneBot group event.

    Preserves Plain, Reply, At/AtAll, Image, Record, Video, Forward, Json/Ark, File, and Face
    without dropping any component type or fabricating arrows.
    """
    from .core_reply_media import extract_bare_image_md5, is_qq_sticker_segment

    msg_obj = getattr(event, "message_obj", None)
    raw = getattr(msg_obj, "raw_message", None)
    raw_segments = raw.get("message") if isinstance(raw, Mapping) and isinstance(raw.get("message"), list) else ()
    native_parts = tuple(getattr(msg_obj, "message", ()) or ())
    bot_ids = bot_mention_ids(event, account_id) if event is not None else {str(account_id or "")}
    stt_text = trusted_record_stt_transcript(event) if event is not None else ""

    plain_pieces: list[str] = []
    reply_info: dict[str, str] = {}
    mentions: list[dict[str, Any]] = []
    mention_all = False
    images: list[dict[str, Any]] = []
    image_targets: list[Any] = []
    records: list[dict[str, Any]] = []
    videos: list[dict[str, Any]] = []
    forwards: list[dict[str, Any]] = []
    cards: list[dict[str, str]] = []
    files: list[dict[str, Any]] = []
    faces: list[dict[str, str]] = []

    seen_mention_keys: set[tuple[str, bool]] = set()
    img_slot = 0

    def _add_mention(target_id: str, name: str = "") -> None:
        nonlocal mention_all
        tid = _safe_str(target_id, 128)
        if tid.lower() == "all":
            mention_all = True
            return
        is_self = bool(tid and tid in bot_ids)
        clean_name = _safe_str(name, 80).lstrip("@").strip()
        if not clean_name and tid and isinstance(display_names, Mapping):
            clean_name = _safe_str(display_names.get(tid), 80).lstrip("@").strip()
        key = (tid, is_self)
        if key in seen_mention_keys and not clean_name:
            return
        if key in seen_mention_keys:
            for m in mentions:
                if (m["target_id"], m["is_self"]) == key and not m["name"] and clean_name:
                    m["name"] = clean_name
            return
        seen_mention_keys.add(key)
        mentions.append({"target_id": tid, "name": clean_name, "is_self": is_self})

    # Pass 1: inspect native AstrBot components (carries resolved Reply.chain / sender_nickname / At.name).
    native_image_parts: list[Any] = []
    for part in native_parts:
        kind = str(component_kind(part) or type(part).__name__ or "")
        if kind == "Plain":
            txt = getattr(part, "text", None)
            if isinstance(txt, str) and txt:
                plain_pieces.append(txt)
        elif kind == "At":
            at_id = (
                getattr(part, "qq", None)
                or getattr(part, "user_id", None)
                or getattr(part, "id", None)
                or ""
            )
            at_name = getattr(part, "name", "") or getattr(part, "username", "") or ""
            _add_mention(at_id, at_name)
        elif kind == "AtAll":
            mention_all = True
        elif kind == "Reply":
            rid = _safe_str(
                getattr(part, "id", None) or getattr(part, "message_id", None) or "",
                128,
            )
            qsid = _safe_str(getattr(part, "sender_id", ""), 128)
            qname = _safe_str(getattr(part, "sender_nickname", "") or getattr(part, "sender_name", ""), 80)
            qtext = _safe_str(getattr(part, "message_str", "") or getattr(part, "text", ""), 300)
            if not qtext:
                chain = getattr(part, "chain", None)
                if isinstance(chain, (list, tuple)):
                    qbits = []
                    for c in chain:
                        ckind = component_kind(c)
                        if ckind == "Plain" and isinstance(getattr(c, "text", None), str):
                            qbits.append(c.text)
                        elif ckind == "File":
                            c_raw = getattr(c, "file_", "") if hasattr(c, "file_") else getattr(c, "file", "")
                            c_fname = _safe_file_basename(
                                getattr(c, "name", "") or c_raw or getattr(c, "path", "") or getattr(c, "url", "")
                            )
                            if is_audio_file_name(c_fname):
                                qtr = (
                                    trusted_audio_file_transcript(event, filename=c_fname, source_kind="quoted")
                                    if event is not None
                                    else ""
                                )
                                if qtr:
                                    qbits.append(f"[音频文件 {c_fname}: {qtr}]")
                                else:
                                    qbits.append(f"[音频文件: {c_fname}]")
                    qtext = _safe_str("".join(qbits), 300)
            if rid:
                reply_info["reply_to_message_id"] = rid
            if qsid:
                reply_info["quoted_sender_id"] = qsid
            if qname:
                reply_info["quoted_sender_name"] = qname
            if qtext:
                reply_info["quoted_text"] = qtext
        elif kind == "Image":
            native_image_parts.append(part)
        elif kind == "Record":
            rec: dict[str, Any] = {}
            dur = getattr(part, "duration", None)
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                rec["duration"] = round(float(dur), 1)
            if stt_text:
                rec["transcript"] = _safe_str(stt_text, 1200)
            records.append(rec)
        elif kind == "Video":
            vid: dict[str, Any] = {}
            dur = getattr(part, "duration", None)
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                vid["duration"] = round(float(dur), 1)
            fname = _safe_str(getattr(part, "name", "") or getattr(part, "file", "") or getattr(part, "path", ""), 160)
            if fname and not fname.startswith(("http://", "https://", "base64://")):
                try:
                    vid["filename"] = Path(fname).name
                except Exception:
                    vid["filename"] = fname.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:120]
            videos.append(vid)
        elif kind in ("Forward", "Node", "Nodes"):
            fwd: dict[str, Any] = {}
            nodes = getattr(part, "nodes", None)
            if isinstance(nodes, (list, tuple)) and nodes:
                fwd["count"] = len(nodes)
            if isinstance(parsed_forwards, Mapping):
                cards_list = parsed_forwards.get("cards")
                if isinstance(cards_list, list) and cards_list and "count" not in fwd:
                    fwd["count"] = len(cards_list)
                combined = _safe_str(parsed_forwards.get("combined_text") or "", 1600)
                if combined:
                    fwd["summary"] = combined
            forwards.append(fwd)
        elif kind in ("Json", "Ark"):
            raw_card = getattr(part, "data", None) or getattr(part, "text", None)
            title, summary = _extract_card_title_summary(raw_card)
            cards.append({"kind": kind.lower(), "title": title, "summary": summary})
        elif kind == "File":
            raw_file_ref = getattr(part, "file_", "") if hasattr(part, "file_") else getattr(part, "file", "")
            raw_name = (
                getattr(part, "name", "")
                or raw_file_ref
                or getattr(part, "path", "")
                or getattr(part, "url", "")
            )
            safe_fname = _safe_file_basename(raw_name)
            fobj: dict[str, Any] = {"filename": safe_fname}
            fsize = getattr(part, "file_size", None)
            if fsize is None:
                fsize = getattr(part, "size", None)
            if isinstance(fsize, int) and not isinstance(fsize, bool) and fsize >= 0:
                fobj["size"] = fsize
            if event is not None and (is_audio_file_name(safe_fname) or is_audio_file_name(raw_name)):
                file_tr = trusted_audio_file_transcript(
                    event,
                    filename=safe_fname or str(raw_name or ""),
                    source_kind="direct",
                )
                if file_tr:
                    fobj["transcript"] = _safe_str(file_tr, 1200)
            files.append(fobj)
        elif kind in ("Face", "Mface"):
            faces.append({
                "id": _safe_str(getattr(part, "id", ""), 40),
                "name": _safe_str(getattr(part, "summary", "") or getattr(part, "name", ""), 60),
            })

    # Pass 2: enrich from raw OneBot segments (preserves dropped At/Reply/Json/Ark/File/Image metadata).
    raw_image_segs: list[Mapping[str, Any]] = []
    raw_plain_pieces: list[str] = []
    had_native_files = bool(files)
    for seg in raw_segments:
        if not isinstance(seg, Mapping):
            continue
        seg_type = str(seg.get("type") or "").strip().lower()
        data = seg.get("data")
        if not isinstance(data, Mapping):
            continue
        if seg_type == "text":
            txt = data.get("text")
            if isinstance(txt, str) and txt:
                raw_plain_pieces.append(txt)
        elif seg_type == "at":
            _add_mention(data.get("qq", ""), data.get("name", "") or "")
        elif seg_type == "reply":
            rid = _safe_str(data.get("id"), 128)
            if rid and not reply_info.get("reply_to_message_id"):
                reply_info["reply_to_message_id"] = rid
        elif seg_type == "image":
            raw_image_segs.append(seg)
        elif seg_type == "record" and not records:
            rec = {}
            dur = data.get("duration")
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                rec["duration"] = round(float(dur), 1)
            if stt_text:
                rec["transcript"] = _safe_str(stt_text, 1200)
            records.append(rec)
        elif seg_type == "video" and not videos:
            vid = {}
            dur = data.get("duration")
            if isinstance(dur, (int, float)) and not isinstance(dur, bool) and dur > 0:
                vid["duration"] = round(float(dur), 1)
            fname = _safe_str(data.get("file") or data.get("name"), 160)
            if fname and not fname.startswith(("http://", "https://")):
                vid["filename"] = Path(fname).name
            videos.append(vid)
        elif seg_type == "forward" and not forwards:
            fwd = {}
            if isinstance(parsed_forwards, Mapping):
                cards_list = parsed_forwards.get("cards")
                if isinstance(cards_list, list) and cards_list:
                    fwd["count"] = len(cards_list)
                combined = _safe_str(parsed_forwards.get("combined_text") or "", 1600)
                if combined:
                    fwd["summary"] = combined
            forwards.append(fwd)
        elif seg_type in ("json", "ark") and not cards:
            title, summary = _extract_card_title_summary(data.get("data"))
            cards.append({"kind": seg_type, "title": title, "summary": summary})
        elif seg_type == "file":
            raw_name = data.get("name") or data.get("file_name") or data.get("file") or data.get("url")
            safe_fname = _safe_file_basename(raw_name)
            fsize = data.get("file_size")
            if fsize is None:
                fsize = data.get("size")
            matched_existing = False
            if had_native_files:
                for existing_file in files:
                    existing_name = str(existing_file.get("filename") or "")
                    if safe_fname and existing_name and existing_name.casefold() != safe_fname.casefold():
                        continue
                    if not existing_name and safe_fname:
                        existing_file["filename"] = safe_fname
                    if "size" not in existing_file and isinstance(fsize, int) and not isinstance(fsize, bool) and fsize >= 0:
                        existing_file["size"] = fsize
                    if (
                        "transcript" not in existing_file
                        and event is not None
                        and is_audio_file_name(existing_file.get("filename") or safe_fname)
                    ):
                        file_tr = trusted_audio_file_transcript(
                            event,
                            filename=str(existing_file.get("filename") or safe_fname),
                            source_kind="direct",
                        )
                        if file_tr:
                            existing_file["transcript"] = _safe_str(file_tr, 1200)
                    matched_existing = True
                    break
            if not matched_existing and len(files) < 8:
                fobj = {"filename": safe_fname}
                if isinstance(fsize, int) and not isinstance(fsize, bool) and fsize >= 0:
                    fobj["size"] = fsize
                if event is not None and (is_audio_file_name(safe_fname) or is_audio_file_name(raw_name)):
                    file_tr = trusted_audio_file_transcript(
                        event,
                        filename=safe_fname or str(raw_name or ""),
                        source_kind="direct",
                    )
                    if file_tr:
                        fobj["transcript"] = _safe_str(file_tr, 1200)
                files.append(fobj)
        elif seg_type in ("face", "mface") and not faces:
            faces.append({
                "id": _safe_str(data.get("id") or data.get("emoji_id"), 40),
                "name": _safe_str(data.get("summary") or data.get("text"), 60),
            })

    # Reconcile native Image components & raw OneBot image segments cleanly.
    total_imgs = max(len(native_image_parts), len(raw_image_segs))
    for i in range(total_imgs):
        npart = native_image_parts[i] if i < len(native_image_parts) else None
        rseg = raw_image_segs[i] if i < len(raw_image_segs) else None
        rdata = rseg.get("data") if isinstance(rseg, Mapping) and isinstance(rseg.get("data"), Mapping) else {}
        url = _safe_str(
            (getattr(npart, "url", "") if npart is not None else "") or rdata.get("url") or "",
            2048,
        )
        file_ref = _safe_str(
            (
                (getattr(npart, "file", "") or getattr(npart, "path", ""))
                if npart is not None
                else ""
            )
            or rdata.get("file")
            or "",
            2048,
        )
        file_id = _safe_str(rdata.get("file_id") or (getattr(npart, "file_id", "") if npart is not None else ""), 512)
        try:
            md5_hex = (
                extract_bare_image_md5(file_ref)
                or extract_bare_image_md5(file_id)
                or extract_bare_image_md5(url)
                or ""
            )
        except Exception:
            md5_hex = ""
        summary = _safe_str(
            rdata.get("summary") or (getattr(npart, "summary", "") if npart is not None else ""),
            120,
        )
        try:
            is_sticker = is_qq_sticker_segment(npart, rseg)
        except Exception:
            is_sticker = False
        is_animated = bool(
            str(file_ref).lower().endswith(".gif")
            or str(url).lower().endswith(".gif")
            or "动图" in summary
            or "gif" in summary.lower()
        )
        images.append({
            "slot_index": img_slot,
            "sha256": "",
            "md5": md5_hex,
            "caption": "",
            "summary": summary,
            "is_sticker": is_sticker,
            "is_animated": is_animated,
            "file_ref": _safe_str(file_ref, 256),
        })
        if callable(image_collector):
            b64 = str(rdata.get("base64") or "").strip()
            target = image_collector(
                slot_index=img_slot,
                url=url,
                file_ref=file_ref,
                file_id=file_id,
                base64_data=b64,
                md5=md5_hex,
                is_sticker=is_sticker,
                is_animated=is_animated,
                summary=summary,
            )
            if target is not None:
                image_targets.append(target)
        img_slot += 1

    plain_text = "".join(plain_pieces) if plain_pieces else "".join(raw_plain_pieces)
    components: dict[str, Any] = {}
    if plain_text:
        components["plain_text"] = plain_text
    if reply_info:
        components["reply"] = reply_info
    if mentions:
        components["mentions"] = mentions
    if mention_all:
        components["mention_all"] = True
    if images:
        components["images"] = images
    if records:
        components["records"] = records
    if videos:
        components["videos"] = videos
    if forwards:
        components["forwards"] = forwards
    if cards:
        components["cards"] = cards
    if files:
        components["files"] = files
    if faces:
        components["faces"] = faces

    return components, tuple(image_targets)


def dedupe_host_group_icl_parts(
    request: Any,
    *,
    application: Any = None,
    context: Any = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """Community coexistence: extract unique ``[Image: ...]`` captions and strip AstrBot ``group_icl`` overlap.

    Operates strictly on Zone C ``request.extra_user_content_parts`` — never mutates Zone A/B.
    """
    if not enabled or request is None:
        return {"stripped": 0, "extracted_captions": ()}
    parts = getattr(request, "extra_user_content_parts", None)
    if not isinstance(parts, list) or not parts:
        return {"stripped": 0, "extracted_captions": ()}

    extracted: list[str] = []
    stripped_count = 0
    new_parts: list[Any] = []
    for part in parts:
        raw_text = part.get("text") if isinstance(part, Mapping) else getattr(part, "text", None)
        if isinstance(raw_text, str) and is_host_group_icl_reminder(raw_text):
            cleaned, captions, did_strip = strip_host_group_icl_reminder(raw_text)
            if did_strip:
                stripped_count += 1
                for cap in captions:
                    if cap not in extracted:
                        extracted.append(cap)
                if cleaned:
                    if isinstance(part, dict):
                        cloned = dict(part)
                        cloned["text"] = cleaned
                        new_parts.append(cloned)
                    elif hasattr(part, "text"):
                        import copy as _copy
                        try:
                            cloned = _copy.copy(part)
                            cloned.text = cleaned
                            new_parts.append(cloned)
                        except Exception:
                            try:
                                from astrbot.core.agent.message import TextPart
                                cloned = TextPart(text=cleaned)
                                if getattr(part, "is_temp", False) or getattr(part, "_is_temp", False):
                                    cloned = cloned.mark_as_temp()
                                new_parts.append(cloned)
                            except Exception:
                                new_parts.append(part)
                    else:
                        new_parts.append(part)
                continue
        new_parts.append(part)

    if stripped_count:
        parts[:] = new_parts
        if extracted:
            existing_lurking_text = "\n".join(
                str(p.get("text") if isinstance(p, Mapping) else getattr(p, "text", "") or "")
                for p in parts
            )
            missing_caps = [cap for cap in extracted if cap not in existing_lurking_text]
            if missing_caps:
                try:
                    from astrbot.core.agent.message import TextPart

                    note = "[补录群聊图片描述] " + "；".join(f"[图片: {c}]" for c in missing_caps[:8])
                    parts.append(TextPart(text=note).mark_as_temp())
                except Exception:
                    pass
    return {"stripped": stripped_count, "extracted_captions": tuple(extracted)}


__all__ = [
    "LURKING_CONTEXT_EXTRA",
    "dedupe_host_group_icl_parts",
    "extract_lossless_group_components",
    "extract_sender_identity",
]
