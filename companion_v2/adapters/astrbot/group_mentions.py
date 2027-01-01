"""Group mention positions from native components and QQ Official source text."""

from collections.abc import Mapping
import re
from types import SimpleNamespace

from companion_v2.conversation.group_timing import SELF_MENTION
from .group_quotes import mention_text
from .voice_stt import (
    ASTRBOT_STT_TRANSCRIPTS_EXTRA,
    AUDIO_FILE_EXTENSIONS,
    STT_EXTRA_KEYS,
    VOICE_TRANSCRIPT_PREFIX,
    is_audio_file_name,
    read_stt_extra,
    trusted_audio_file_transcript,
    trusted_audio_file_transcript_with_source,
    trusted_record_stt_transcript,
    trusted_stt_extra_transcript,
    trusted_stt_extra_with_source,
    trusted_stt_transcript,
)


QQ_MENTION = re.compile(r'<@!?(?P<short>[^<>\s]+)>|<qqbot-at-user\s+id="(?P<xml>[^"]+)"\s*/>')
OFFICIAL_PLATFORMS = {"qq_official", "qq_official_webhook"}

# Standard OneBot v11 / QQNT system face ID -> readable label lookup.
QQ_FACE_NAMES: Mapping[str, str] = {
    "0": "惊讶", "1": "撇嘴", "2": "色", "4": "得意", "5": "流泪", "6": "害羞",
    "9": "大哭", "10": "尴尬", "12": "调皮", "13": "呲牙", "14": "微笑", "16": "酷",
    "20": "偷笑", "21": "可爱", "26": "惊恐", "28": "憨笑", "29": "悠闲", "30": "奋斗",
    "32": "疑问", "36": "衰", "37": "骷髅", "39": "再见", "46": "猪头", "49": "拥抱",
    "53": "蛋糕", "60": "咖啡", "63": "玫瑰", "64": "凋谢", "66": "爱心", "67": "心碎",
    "74": "太阳", "75": "月亮", "76": "赞", "77": "踩", "78": "握手", "79": "胜利",
    "89": "西瓜", "99": "鼓掌", "109": "亲亲", "118": "抱拳", "124": "OK", "144": "喝彩",
    "175": "眨眼", "176": "小纠结", "179": "狗头", "182": "笑哭", "212": "托腮",
    "277": "汪汪", "281": "无眼笑", "297": "拜谢", "307": "喵喵", "311": "打call",
    "314": "仔细分析", "318": "崇拜", "319": "比心", "320": "庆祝", "324": "吃糖",
    "337": "花朵脸", "351": "敲敲",
}
_GENERIC_FACE_LABELS = frozenset({"", "表情", "动画表情", "qq表情", "超级表情"})


def _clean_face_token(raw, *, limit: int = 40) -> str:
    if raw is None or isinstance(raw, bool):
        return ""
    text = " ".join(str(raw).replace("\x00", "").split()).strip()
    return text[:limit] if len(text) > limit else text


def format_qq_face_marker(part_or_data) -> str:
    """Format a QQ Face / Mface component into a readable marker preserving its ID/label."""
    data = part_or_data.get("data", part_or_data) if isinstance(part_or_data, Mapping) else part_or_data
    raw_id = _get(data, "id")
    if raw_id is None or str(raw_id).strip() == "":
        raw_id = _get(data, "emoji_id")
    face_id = _clean_face_token(raw_id, limit=40)
    raw_label = ""
    for field_name in ("summary", "name", "text"):
        val = _get(data, field_name)
        if isinstance(val, str) and val.strip():
            raw_label = val
            break
    label = _clean_face_token(raw_label, limit=40).strip("[]【】").strip()
    if label.casefold() in _GENERIC_FACE_LABELS:
        label = ""
    if not label and face_id:
        label = QQ_FACE_NAMES.get(face_id, "")
    if label and face_id:
        return f"[QQ表情:{label}#{face_id}]"
    if label:
        return f"[QQ表情:{label}]"
    if face_id:
        return f"[QQ表情:{face_id}]"
    return "[表情]"


def _get(value, name, default=None):
    return value.get(name, default) if isinstance(value, Mapping) else getattr(value, name, default)


def component_kind(part):
    kind = _get(part, "type")
    return getattr(kind, "value", kind)


def bot_mention_ids(event, account_id):
    if _get(_get(event, "platform_meta"), "name") == "discord":
        # Discord's account key is an adapter instance, not a mentionable user.
        return {str(event.message_obj.self_id)}
    identifiers = {str(account_id)}
    self_id = str(getattr(getattr(event, "message_obj", None), "self_id", "") or "").strip()
    if self_id:
        identifiers.add(self_id)
    if _get(_get(event, "platform_meta"), "name") in OFFICIAL_PLATFORMS:
        raw = getattr(event.message_obj, "raw_message", None)
        mentions = _get(raw, "mentions") or _get(_get(raw, "raw_data"), "mentions", ())
        identifiers.update(str(_get(item, "id")) for item in mentions
                           if _get(item, "is_you") is True and _get(item, "id") is not None)
        identifiers.add("qq_official")
    return identifiers


def official_mention_targets(event):
    """Other QQ mentions may remain in Plain, including debounced messages."""
    if _get(_get(event, "platform_meta"), "name") not in OFFICIAL_PLATFORMS:
        return ()
    raw = getattr(event.message_obj, "raw_message", None)
    mentions = _get(raw, "mentions") or _get(_get(raw, "raw_data"), "mentions", ())
    targets = tuple(str(_get(item, "id")) for item in mentions if _get(item, "id") is not None)
    return targets + tuple(match.group("short") or match.group("xml")
                 for part in event.message_obj.message if component_kind(part) == "Plain"
                 for match in QQ_MENTION.finditer(part.text))


def _official_original(event, identifiers):
    raw = getattr(event.message_obj, "raw_message", None)
    content = _get(raw, "content")
    if not isinstance(content, str):
        content = _get(_get(raw, "raw_data"), "content")
    if not isinstance(content, str):
        return None
    tokens = [match.group() for match in QQ_MENTION.finditer(content)
              if (match.group("short") or match.group("xml")) in identifiers]
    if not tokens:
        return None
    # Match the adapter's projection before using raw content: debounce and
    # other input transforms can leave raw_message pointing at an older body.
    pattern = "(?:" + "|".join(re.escape(token) for token in set(tokens)) + ")"
    projected = re.sub(r"(?:[ \t]*" + pattern + r"[ \t]*)+", " ", content).strip()
    from astrbot.core.platform.sources.qqofficial.qqofficial_platform_adapter import QQOfficialPlatformAdapter
    parse_face = getattr(QQOfficialPlatformAdapter, "_parse_face_message", lambda text: text)
    plain = "".join(part.text for part in event.message_obj.message if component_kind(part) == "Plain")
    # The host adapter may collapse the spaces around a removed At into a
    # single blank; compare after whitespace normalization so a stale raw body
    # is still rejected without losing a valid mention-only message.
    normalized = lambda value: " ".join(parse_face(value).split())
    if normalized(plain) not in (normalized(projected), normalized(content.strip())):
        return None
    restored = QQ_MENTION.sub(lambda match: SELF_MENTION
        if (match.group("short") or match.group("xml")) in identifiers else match.group(), content)
    return parse_face(restored).strip()


def group_message_parts(event, account_id, *, native_parts=None):
    """Keep original order; fall back to native components on older hosts."""
    message = event.message_obj
    raw = getattr(message, "raw_message", None)
    segments = _get(raw, "message")
    if native_parts is None and isinstance(segments, list):
        return segments
    parts = tuple(message.message if native_parts is None else native_parts)
    if _get(_get(event, "platform_meta"), "name") not in OFFICIAL_PLATFORMS:
        return parts
    identifiers = bot_mention_ids(event, account_id)
    restored = _official_original(event, identifiers)
    if restored is None:
        return parts
    result, inserted = [], False
    for part in parts:
        kind = component_kind(part)
        if kind == "At" and str(part.qq) in identifiers:
            # Keep component indices stable for the full media intake path.
            result.append(SimpleNamespace(type="Plain", text=""))
            continue
        if kind == "Plain":
            if not inserted:
                result.append(SimpleNamespace(type="Plain", text=restored))
                inserted = True
            else:
                result.append(SimpleNamespace(type="Plain", text=""))
        else:
            result.append(part)
    if not inserted and restored:
        result.append(SimpleNamespace(type="Plain", text=restored))
    return result


def current_mention_text(target, event, account_id, *, display_names=None, fallback_name=""):
    if target is not None and str(target).strip() in bot_mention_ids(event, account_id):
        return SELF_MENTION
    return mention_text(target, account_id, display_names=display_names, fallback_name=fallback_name)


def _part_file_name(part) -> str:
    data = part.get("data", {}) if isinstance(part, Mapping) else part
    for key in ("name", "file_name", "file_", "path"):
        val = _get(data, key, "")
        if isinstance(val, str) and val.strip():
            return val.replace("\\", "/").rsplit("/", 1)[-1].strip()[:200]
    if isinstance(data, Mapping) or not hasattr(data, "file_"):
        val = _get(data, "file", "")
        if isinstance(val, str) and val.strip():
            return val.replace("\\", "/").rsplit("/", 1)[-1].strip()[:200]
    return ""


def group_message_text(event, account_id, *, display_names=None):
    """Text and mentions for the model, folding trusted upstream voice/audio-file transcripts cleanly."""
    stt_text = trusted_record_stt_transcript(event)
    parts = group_message_parts(event, account_id)
    existing_plain = "\n".join(
        _get(p.get("data", {}) if isinstance(p, Mapping) else p, "text", "")
        for p in parts
        if component_kind(p) in ("Plain", "text")
        and isinstance(_get(p.get("data", {}) if isinstance(p, Mapping) else p, "text", ""), str)
    )
    text = []
    stt_used = False
    for part in parts:
        kind = component_kind(part)
        data = part.get("data", {}) if isinstance(part, Mapping) else part
        if kind in ("Plain", "text"):
            piece = _get(data, "text", "")
            if stt_text and isinstance(piece, str) and piece.strip() == "[语音消息]" and not stt_used:
                text.append(VOICE_TRANSCRIPT_PREFIX + stt_text)
                stt_used = True
            else:
                if stt_text and isinstance(piece, str) and stt_text in piece:
                    stt_used = True
                text.append(piece)
        elif kind in ("At", "at"):
            inline_name = _get(data, "name", "")
            text.append(
                current_mention_text(
                    _get(data, "qq"),
                    event,
                    account_id,
                    display_names=display_names,
                    fallback_name=inline_name if isinstance(inline_name, str) else "",
                )
            )
        elif kind in ("Face", "Mface", "face", "mface"):
            text.append(format_qq_face_marker(data))
        elif kind in ("Record", "record") and stt_text and not stt_used:
            text.append(VOICE_TRANSCRIPT_PREFIX + stt_text)
            stt_used = True
        elif kind in ("File", "file"):
            fname = _part_file_name(part)
            if is_audio_file_name(fname):
                file_tr = trusted_audio_file_transcript(event, filename=fname, source_kind="direct")
                if file_tr:
                    rendered_tag = f"[音频文件 {fname}: {file_tr}]"
                    already_tagged = (
                        rendered_tag in existing_plain
                        or rendered_tag in "".join(text)
                        or bool(
                            re.search(
                                r"\[(?:引用)?音频文件\s+"
                                + re.escape(fname)
                                + r"(?:\s*[（(][^）)\n]+[）)])?\s*\][：:]\s*"
                                + re.escape(file_tr),
                                existing_plain,
                            )
                        )
                    )
                    if not already_tagged:
                        text.append(rendered_tag)
    return "".join(text)
