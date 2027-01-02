"""V1「生活说说」：低频、按概率把角色自己的生活发到 QQ 空间。

V1 的对应配置是 ``enable_qzone_life_publish`` +
``qzone_life_publish_min_interval_hours`` + ``qzone_life_publish_probability``
+ ``qzone_life_publish_max_daily``。V2 已经有一套完整的空间发布链路
（``qzone/service.py``：capability、凭据、policy、operation 账本、未知结果
不重放），缺的只是「什么时候写、写什么、什么时候发」这一层。

分工和评论扫描一致：本模块只做**判定与文本准备**，不发网络请求。
真正的发布交给 ``QzoneService.publish``，间隔/每日上限/去重仍由
``qzone/policy.py`` 在发布时再检查一次。

两条纪律：
* **先记账再调用模型**：模型调用和发布都可能耗时或失败，先写 ``attempt``
  标记，失败或结果未知都不会在下一个检查周期立刻重来。
* **同一次尝试只有一个操作键**：``operation_key`` 由「角色 + 尝试时刻」派生，
  未知结果不会被当成新操作重发。
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import re

from companion_v2.execution.models import digest, normalize_utc

from .configuration import (
    LIFE_PUBLISH_LENGTH_RHYTHMS,
    LIFE_PUBLISH_STYLE_PRESETS,
    LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS,
)
from .policy import (
    _resolve_timezone,
    action_reason,
    life_publish_daily_limit_reached,
    life_publish_pause_reason,
    local_day,
    topic_reason,
)
from .topics import QzoneScene, QzoneTopic


KIND = "qzone.life_publish.v1"
ATTEMPT_KEY = "life_publish_attempt"
RETRY_KEY = "life_publish_retry_at"
TOPIC = QzoneTopic.LIFE_DOCUMENTARY
SCENE = QzoneScene.ROLE_ACTIVITY
TOPIC_CONFIDENCE = 0.82
MAX_TEXT_CHARS = 300
MAX_PROFILE_CHARS = 1200
MAX_VOICE_CHARS = 1400
MAX_DIARY_CHARS = 800
MAX_STYLE_CHARS = LIFE_PUBLISH_STYLE_PROMPT_MAX_CHARS
MAX_RECENT_POSTS = 8
MAX_RECENT_POST_CHARS = 120
MAX_LIFE_ITEMS = 6
MAX_ALBUM_CANDIDATES = 8
MAX_IMAGE_PROMPT_CHARS = 1000
STYLE_PRESETS = LIFE_PUBLISH_STYLE_PRESETS
LENGTH_RHYTHMS = LIFE_PUBLISH_LENGTH_RHYTHMS


@dataclass(frozen=True)
class LengthSlot:
    slot_id: str
    min_chars: int
    max_chars: int
    max_sentences: int
    max_tokens_plain: int
    max_tokens_json: int


LENGTH_SLOTS: dict[str, LengthSlot] = {
    "photo_only": LengthSlot("photo_only", 0, 0, 0, 220, 420),
    "micro": LengthSlot("micro", 4, 18, 1, 180, 380),
    "brief": LengthSlot("brief", 16, 45, 2, 240, 450),
    "medium": LengthSlot("medium", 35, 75, 3, 300, 520),
    "long": LengthSlot("long", 60, 140, 5, 400, 680),
}
SHORT_POST_THRESHOLD = 35
MEDIUM_POST_THRESHOLD = 45
ESSAY_HARD_LENGTH = 130
ESSAY_SHORT_CADENCE_LENGTH = 85

_LEADING_NOISE = re.compile(r"^[\s\"'“”‘’「」『』【】\[\]()（）《》<>·•\-—…,:;，。！？!?.]+")
_GANG_OPENER = re.compile(r"^刚(?:刚|才)?")
_JINTIAN_OPENER = re.compile(r"^今(?:天|日|早|晚|晨)")
_REPETITIVE_DIARY_OPENERS = ("最近", "此刻", "这会儿", "原来", "其实", "忽然", "突然")


@dataclass(frozen=True)
class CadenceGuidance:
    """Deterministic anti-essay length & opener guidance derived from recent 5 posts."""

    mode: str  # "short_fragment" | "medium_share" | "natural_mix"
    min_chars: int
    max_chars: int
    length_hint: str
    json_text_hint: str
    banned_openers: tuple[str, ...]
    opener_hint: str
    recent_lengths: tuple[int, ...] = ()


@dataclass(frozen=True)
class Decision:
    due: bool
    reason: str
    day: str


@dataclass(frozen=True)
class LifeDraft:
    text: str
    event_summary: str = ""
    image_source: str = "none"
    album_image_id: str = ""
    image_prompt: str = ""
    include_character: bool = False
    fallback_text: str = ""
    skipped: bool = False


def _moment(value):
    try:
        return normalize_utc(datetime.fromisoformat(str(value)), field="qzone life publish clock")
    except (TypeError, ValueError):
        return None


def _last_attempt(state):
    """The most recent publish **or** attempt, so a failure still spaces the retry."""
    values = [_moment(state.last_action_at.get("publish")), _moment(state.last_action_at.get(ATTEMPT_KEY))]
    values = [value for value in values if value is not None]
    return max(values) if values else None


def decide(settings, state, *, now, day=None, timezone_name=None):
    """Whether this check should try one post. Pure: no clock, no network, no model."""
    at = normalize_utc(now, field="qzone life publish clock")
    day = day or local_day(at, timezone_name=timezone_name)
    if reason := life_publish_pause_reason(settings, at, timezone_name=timezone_name):
        return Decision(False, reason, day)
    if life_publish_daily_limit_reached(state, settings, day=day):
        return Decision(False, "daily_limit", day)
    # A failed draft/publish gets a short, explicit retry window instead of
    # occupying the full publishing interval.  Unknown publish results use a
    # long retry window (set by the host), so they are still never replayed.
    retry_at = _moment(state.last_action_at.get(RETRY_KEY))
    last_publish = _moment(state.last_action_at.get("publish"))
    if retry_at is not None and (last_publish is None or last_publish < retry_at):
        if at < retry_at:
            return Decision(False, "retry_wait", day)
        return Decision(True, "due", day)
    try:
        hours = max(1, int(settings.get("life_publish_min_interval_hours") or 6))
    except (TypeError, ValueError):
        hours = 6
    last = _last_attempt(state)
    if last is not None and at - last < timedelta(hours=hours):
        return Decision(False, "interval", day)
    return Decision(True, "due", day)


def should_attempt(settings, draw):
    """One probability roll. ``0`` never posts, ``1`` always posts."""
    try:
        probability = float(settings.get("life_publish_probability") or 0.0)
    except (TypeError, ValueError):
        probability = 0.0
    probability = min(1.0, max(0.0, probability))
    if probability <= 0:
        return False
    if probability >= 1:
        return True
    return draw < probability


def retry_interval(settings):
    try:
        minutes = int(settings.get("life_publish_retry_minutes") or 30)
    except (TypeError, ValueError):
        minutes = 30
    return timedelta(minutes=min(24 * 60, max(5, minutes)))


def review_due(settings, state, *, context_key, at, timezone_name, diaries, activities):
    """Give a sustained JEV skip a second opinion, never a forced publication."""
    previous = state.life_gate
    if (not settings.get("life_publish_review_enabled", True)
            or settings.get("qzone_gate_engine") != "auto_jev"
            or previous.get("window") != context_key or previous.get("tier") not in ("jev", "review")
            or previous.get("choice") != "skip"):
        return False
    since = _moment(previous.get("skipped_since"))
    if since is None or at < since + retry_interval(settings):
        return False
    reviewed = _moment(state.last_action_at.get("life_publish_review"))
    if reviewed and local_day(reviewed, timezone_name) >= local_day(at, timezone_name):
        return False
    return bool(diaries) or any(
        item.get("state") in ("active", "completed") and item.get("kind") != "sleep"
        for item in activities
    )


def publish_preflight_reason(state, settings, *, at, day=None, timezone_name=None):
    """Return a policy code when a known publish condition blocks this attempt."""
    resolved_day = day or local_day(at, timezone_name=timezone_name)
    if life_publish_daily_limit_reached(state, settings, day=resolved_day):
        return "daily_limit"
    code, _ = topic_reason(state, settings, topic=TOPIC, scene=SCENE,
                           confidence=TOPIC_CONFIDENCE, topic_confirmed=True, at=at, day=resolved_day)
    if code:
        return code
    return "qzone_action_blocked" if action_reason(state, settings, kind="publish", at=at, day=resolved_day) else ""


def _sample_weighted(weights, draw):
    try:
        roll = float(draw)
    except (TypeError, ValueError):
        roll = 0.0
    roll = min(0.999999, max(0.0, roll))
    cumulative = 0.0
    for slot_id, weight in weights:
        cumulative += weight
        if roll < cumulative:
            return LENGTH_SLOTS[slot_id]
    return LENGTH_SLOTS[weights[-1][0]]


def choose_length_slot(settings, draw, *, can_attach_image=False) -> LengthSlot:
    """Deterministically sample one human-like length/format slot from settings and a random draw."""
    cfg = settings if isinstance(settings, dict) else {}
    preset = str(cfg.get("life_publish_style_preset") or "natural_feed").strip()
    if preset not in STYLE_PRESETS:
        preset = "natural_feed"
    rhythm = str(cfg.get("life_publish_length_rhythm") or "varied").strip()
    if rhythm not in LENGTH_RHYTHMS:
        rhythm = "varied"
    allow_photo = bool(cfg.get("life_publish_allow_photo_only", False)) and bool(can_attach_image)

    if rhythm == "short":
        return LENGTH_SLOTS["micro"] if preset == "minimal_photo" else LENGTH_SLOTS["brief"]
    if rhythm == "medium":
        return LENGTH_SLOTS["medium"]
    if rhythm == "long":
        return LENGTH_SLOTS["long"]

    # rhythm == "varied"
    if preset == "classic_diary":
        return LENGTH_SLOTS["long"]
    if preset == "minimal_photo":
        if allow_photo:
            return _sample_weighted((("photo_only", 0.50), ("micro", 0.40), ("brief", 0.10)), draw)
        return _sample_weighted((("micro", 0.75), ("brief", 0.25)), draw)
    # natural_feed
    if allow_photo:
        return _sample_weighted(
            (("photo_only", 0.18), ("micro", 0.37), ("brief", 0.33), ("medium", 0.12)),
            draw,
        )
    return _sample_weighted((("micro", 0.42), ("brief", 0.43), ("medium", 0.15)), draw)


def operation_key(owner, day, attempt_at):
    """Stable for one attempt, distinct across attempts and roles."""
    return "qzone-life:" + digest([KIND, str(owner), str(day),
                                   normalize_utc(attempt_at, field="qzone life publish clock").isoformat()])


def _clean(value, limit):
    text = " ".join(str(value or "").split())
    return text[:limit]


def _clean_multiline(value, limit):
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        raw = "\n".join(str(item or "") for item in value)
    else:
        raw = str(value)
    normalized = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [" ".join(line.split()) for line in normalized.split("\n")]
    kept = [line for line in lines if line]
    if not kept:
        return ""
    return "\n".join(kept)[:limit].strip()


def profile_line(profile):
    """One bounded line of stable character facts for the drafting prompt."""
    if not isinstance(profile, dict):
        return ""
    parts = []
    for key, label, limit in (
        ("name", "姓名", 160),
        ("gender", "性别", 160),
        ("species", "种族", 160),
        ("personality", "性格", 280),
        ("occupation", "身份", 160),
        ("hobbies", "爱好", 160),
        ("daily_habits", "日常", 160),
    ):
        value = _clean(profile.get(key), limit)
        if value:
            parts.append(f"{label}：{value}")
    return _clean("；".join(parts), MAX_PROFILE_CHARS)


def voice_block(profile):
    """Extract voice/tone/taboo/example fields so Zone drafts sound like the actual character."""
    if not isinstance(profile, dict):
        return ""
    parts = []
    used = 0
    for key, label, limit in (
        ("first_person", "第一人称", 20),
        ("speech_style", "说话风格与标点习惯", 420),
        ("emotional_style", "情绪表达方式", 320),
        ("signature_phrases", "常用口癖参考（勿硬塞）", 160),
        ("taboos", "表达禁忌", 320),
        ("voice_examples", "本人说话示例（感受语气节奏，不要照抄原句）", 360),
    ):
        value = _clean_multiline(profile.get(key), limit)
        if not value:
            continue
        piece = f"{label}：{value}"
        if used + len(piece) > MAX_VOICE_CHARS:
            remain = MAX_VOICE_CHARS - used
            if remain > 24:
                parts.append(piece[:remain].rstrip())
            break
        parts.append(piece)
        used += len(piece) + 1
    return "\n".join(parts)


def _recent_posts_block(recent_publish_texts):
    if not recent_publish_texts or isinstance(recent_publish_texts, (str, bytes)):
        return ""
    snippets = []
    for item in tuple(recent_publish_texts)[-MAX_RECENT_POSTS:]:
        cleaned = _clean(item, MAX_RECENT_POST_CHARS)
        if cleaned:
            snippets.append(f"- {cleaned}")
    return "\n".join(snippets)


def _recent_events_block(recent_publish_events):
    if not recent_publish_events or isinstance(recent_publish_events, (str, bytes)):
        return ""
    snippets = []
    for item in tuple(recent_publish_events)[-MAX_RECENT_POSTS:]:
        cleaned = _clean(item, MAX_RECENT_POST_CHARS)
        if cleaned:
            snippets.append(f"- {cleaned}")
    return "\n".join(snippets)


def _diary_block(diary):
    if not diary:
        return ""
    if isinstance(diary, str):
        return _clean(diary, MAX_DIARY_CHARS)
    if isinstance(diary, (list, tuple)):
        lines = []
        used = 0
        for item in diary[:3]:
            if isinstance(item, dict):
                day = _clean(item.get("local_date"), 20)
                body = _clean(item.get("body"), 400)
                line = f"[{day}] {body}".strip() if day and body else body
            else:
                line = _clean(item, 400)
            if not line:
                continue
            if used + len(line) > MAX_DIARY_CHARS:
                remain = MAX_DIARY_CHARS - used
                if remain > 20:
                    lines.append(line[:remain])
                break
            lines.append(line)
            used += len(line)
        return "\n".join(lines)
    return _clean(diary, MAX_DIARY_CHARS)


def _format_activity_time(raw, *, timezone_name=None):
    moment = _moment(raw)
    if moment is not None:
        return moment.astimezone(_resolve_timezone(timezone_name)).strftime("%Y-%m-%d %H:%M")
    return _clean(raw, 32)


def _sort_activities_recent_first(activities):
    indexed = list(enumerate(tuple(activities)))
    dated = []
    undated = []
    for idx, item in indexed:
        raw_ts = item.get("updated_at") if isinstance(item, dict) else None
        moment = _moment(raw_ts) if raw_ts else None
        if moment is not None:
            dated.append((moment, idx, item))
        else:
            undated.append((idx, item))
    dated.sort(key=lambda entry: (-entry[0].timestamp(), entry[1]))
    return [entry[2] for entry in dated] + [entry[1] for entry in undated]


def _activities_block(activities, *, timezone_name=None):
    if not activities or isinstance(activities, (str, bytes)):
        return ""
    lines = []
    for item in _sort_activities_recent_first(activities)[:MAX_LIFE_ITEMS]:
        if isinstance(item, dict):
            state = _clean(item.get("state"), 24)
            when = _format_activity_time(item.get("updated_at"), timezone_name=timezone_name)
            desc = _clean(item.get("description"), 140)
            checkpoint = _clean(item.get("checkpoint"), 100)
            reflection = _clean(item.get("reflection"), 120)
            parts = [f"[{state}]" if state else "", when, desc]
            if checkpoint:
                parts.append(f"进度：{checkpoint}")
            if reflection:
                parts.append(f"感想：{reflection}")
            line = " ".join(part for part in parts if part)
        else:
            line = _clean(item, 180)
        if line:
            lines.append(f"- {line}")
    return "\n".join(lines)


def _schedules_block(schedules):
    if not schedules or isinstance(schedules, (str, bytes)):
        return ""
    lines = []
    for item in tuple(schedules)[:MAX_LIFE_ITEMS]:
        if isinstance(item, dict):
            start = _clean(item.get("start"), 32)
            end = _clean(item.get("end"), 32)
            title = _clean(item.get("title"), 100)
            detail = _clean(item.get("detail"), 120)
            state = _clean(item.get("state"), 24)
            window = f"{start}~{end}" if start and end else start
            parts = [f"[{state}]" if state else "", window, title]
            if detail:
                parts.append(f"({detail})")
            line = " ".join(part for part in parts if part)
        else:
            line = _clean(item, 180)
        if line:
            lines.append(f"- {line}")
    return "\n".join(lines)


def _album_block(album_candidates):
    if not album_candidates or isinstance(album_candidates, (str, bytes)):
        return ""
    lines = []
    for item in tuple(album_candidates)[:MAX_ALBUM_CANDIDATES]:
        if not isinstance(item, dict):
            continue
        image_id = _clean(item.get("image_id"), 180)
        if not image_id:
            continue
        created = _clean(item.get("created_at"), 32)
        summary = _clean(item.get("summary"), 120)
        lines.append(f"- image_id={image_id} | 时间={created} | 说明={summary or '相册图片'}")
    return "\n".join(lines)


def _fp_clean(value, limit):
    return "".join(str(value or "").split())[:limit]


def _normalize_diaries_for_fingerprint(diaries):
    if not diaries:
        return []
    if isinstance(diaries, str):
        cleaned = _fp_clean(diaries, MAX_DIARY_CHARS)
        return [{"local_date": "", "body": cleaned}] if cleaned else []
    if not isinstance(diaries, (list, tuple)):
        cleaned = _fp_clean(diaries, MAX_DIARY_CHARS)
        return [{"local_date": "", "body": cleaned}] if cleaned else []
    normalized = []
    for item in diaries[:3]:
        if isinstance(item, dict):
            day = _fp_clean(item.get("local_date"), 20)
            body = _fp_clean(item.get("body"), MAX_DIARY_CHARS)
            if day or body:
                normalized.append({"local_date": day, "body": body})
        else:
            body = _fp_clean(item, MAX_DIARY_CHARS)
            if body:
                normalized.append({"local_date": "", "body": body})
    return normalized


def _normalize_activities_for_fingerprint(activities):
    if not activities or isinstance(activities, (str, bytes)):
        return []
    normalized = []
    for item in tuple(activities)[:MAX_LIFE_ITEMS]:
        if isinstance(item, dict):
            entry = {
                "state": _fp_clean(item.get("state"), 24),
                "description": _fp_clean(item.get("description"), 140),
                "checkpoint": _fp_clean(item.get("checkpoint"), 100),
                "reflection": _fp_clean(item.get("reflection"), 120),
                "updated_at": _fp_clean(item.get("updated_at"), 48),
            }
            if any(entry.values()):
                normalized.append(entry)
        else:
            line = _fp_clean(item, 180)
            if line:
                normalized.append({"text": line})
    return normalized


def _normalize_schedules_for_fingerprint(schedules):
    if not schedules or isinstance(schedules, (str, bytes)):
        return []
    normalized = []
    for item in tuple(schedules)[:MAX_LIFE_ITEMS]:
        if isinstance(item, dict):
            entry = {
                "state": _fp_clean(item.get("state"), 24),
                "title": _fp_clean(item.get("title"), 100),
                "detail": _fp_clean(item.get("detail"), 120),
                "start": _fp_clean(item.get("start"), 32),
                "end": _fp_clean(item.get("end"), 32),
            }
            if any(entry.values()):
                normalized.append(entry)
        else:
            line = _fp_clean(item, 180)
            if line:
                normalized.append({"text": line})
    return normalized


def material_fingerprint(*, diaries=(), activities=(), schedules=()) -> str:
    """Compute a deterministic fingerprint of recent diary/schedule/activity materials.

    Returns ``""`` when all three life-material sources are empty so roles that
    do not populate diary/activity/schedule tables continue to rely on normal
    interval and recent-post dedup rather than stalling permanently.
    """
    norm_diaries = _normalize_diaries_for_fingerprint(diaries)
    norm_activities = _normalize_activities_for_fingerprint(activities)
    norm_schedules = _normalize_schedules_for_fingerprint(schedules)
    if not norm_diaries and not norm_activities and not norm_schedules:
        return ""
    return digest({
        "kind": "qzone.material_delta.v1",
        "diaries": norm_diaries,
        "activities": norm_activities,
        "schedules": norm_schedules,
    })


def has_material_delta(fingerprint: str, last_fingerprint: str) -> bool:
    """Return False when a non-empty material snapshot matches the last published one."""
    current = str(fingerprint or "").strip()
    previous = str(last_fingerprint or "").strip()
    if not current or not previous:
        return True
    return current != previous


def _leading_text(text: str) -> str:
    return _LEADING_NOISE.sub("", str(text or "").strip())


def _compact_len(text: str) -> int:
    return len("".join(str(text or "").split()))


def _detect_banned_openers(recent_posts: tuple[str, ...]) -> tuple[str, ...]:
    if not recent_posts:
        return ()
    banned: list[str] = []

    def add(token: str) -> None:
        if token and token not in banned:
            banned.append(token)

    cleaned_heads = [_leading_text(post) for post in recent_posts]
    cleaned_heads = [head for head in cleaned_heads if head]
    if not cleaned_heads:
        return ()
    last = cleaned_heads[-1]
    if _GANG_OPENER.match(last):
        for token in ("刚", "刚刚", "刚才"):
            add(token)
    if _JINTIAN_OPENER.match(last):
        for token in ("今天", "今早", "今晚", "今日"):
            add(token)
    for token in _REPETITIVE_DIARY_OPENERS:
        if last.startswith(token):
            add(token)
    # Catch repeated 2-char openers across the last 2 posts or >=2 of last 5.
    prefixes = [head[:2] for head in cleaned_heads if len(head) >= 2]
    if len(prefixes) >= 2 and prefixes[-1] == prefixes[-2]:
        add(prefixes[-1])
    for prefix, count in Counter(prefixes).items():
        if count >= 2:
            add(prefix)
    return tuple(banned[:8])


def cadence_profile(recent_publish_texts=(), *, now=None) -> CadenceGuidance:
    """Derive natural varied social-feed length & opener cadence from the last 5 posts."""
    _ = now
    if not recent_publish_texts or isinstance(recent_publish_texts, (str, bytes)):
        recent = ()
    else:
        recent = tuple(
            cleaned for item in tuple(recent_publish_texts)[-MAX_RECENT_POSTS:]
            if (cleaned := _clean(item, MAX_RECENT_POST_CHARS))
        )
    lengths = tuple(_compact_len(item) for item in recent)
    banned = _detect_banned_openers(recent)

    last_len = lengths[-1] if lengths else 0
    last_two_short = len(lengths) >= 2 and lengths[-1] <= SHORT_POST_THRESHOLD and lengths[-2] <= SHORT_POST_THRESHOLD
    recent_heavy = (
        last_len > SHORT_POST_THRESHOLD
        or (len(lengths) >= 2 and sum(1 for value in lengths[-3:] if value > MEDIUM_POST_THRESHOLD) >= 2)
    )

    if recent_heavy:
        mode = "short_fragment"
        min_chars, max_chars = 12, 35
        length_hint = "12 到 35 字的随手生活短句（一两句讲完当下画面、动作或念头，干脆利落，不要铺垫或结尾升华）"
        json_text_hint = "12到35字的随手短句说说正文"
    elif last_two_short:
        mode = "medium_share"
        min_chars, max_chars = 50, 100
        length_hint = "50 到 100 字的具体生活片段（可以展开写一个小场景的细节，口语自然，依然不要写成抒情日记或总结体）"
        json_text_hint = "50到100字的自然生活片段说说正文"
    else:
        mode = "natural_mix"
        min_chars, max_chars = 12, 100
        length_hint = "12 到 35 字的随手生活短句，或 50 到 100 字的具体小片段（随素材自然发挥，切忌硬凑字数或写成日记体小作文）"
        json_text_hint = "12到35字短句或50到100字生活片段的说说正文"

    if banned:
        joined = " / ".join(banned)
        opener_hint = (
            f"禁止连续以「{joined}」开头（最近刚发过的说说已用过同类起手）；"
            "换个切入点，直接从画面、声音、物件或当下小动作起笔。"
        )
    else:
        opener_hint = (
            "不要机械套用「今天……」「刚……」这类流水账日记开头，直接从具体画面、声音、物件或当下感受切入。"
        )
    return CadenceGuidance(
        mode=mode,
        min_chars=min_chars,
        max_chars=max_chars,
        length_hint=length_hint,
        json_text_hint=json_text_hint,
        banned_openers=banned,
        opener_hint=opener_hint,
        recent_lengths=lengths,
    )


def looks_like_ai_diary_essay(text: str, *, cadence: CadenceGuidance | None = None) -> tuple[bool, tuple[str, ...]]:
    """0ms heuristic screening for AI-diary / essay-like QZone drafts."""
    raw = str(text or "").strip()
    if not raw:
        return False, ()
    reasons: list[str] = []
    compact_len = _compact_len(raw)
    if compact_len > ESSAY_HARD_LENGTH:
        reasons.append("overlong")
    elif cadence is not None and cadence.mode == "short_fragment" and compact_len > ESSAY_SHORT_CADENCE_LENGTH:
        reasons.append("exceeds_short_cadence")
    paragraphs = [line.strip() for line in raw.splitlines() if line.strip()]
    if len(paragraphs) >= 3:
        reasons.append("multi_paragraph")
    head = _leading_text(raw)
    if cadence is not None and cadence.banned_openers:
        if any(head.startswith(opener) for opener in cadence.banned_openers):
            reasons.append("banned_consecutive_opener")
    return bool(reasons), tuple(reasons)


def build_privacy_cleanup_request(text: str, *, profile=None, style=""):
    """Single-shot rewrite prompt when public_text_guard flags private/internal leakage."""
    system = (
        "你在帮角色把一条准备发到公开 QQ 空间的说说草稿做隐私脱敏改写。"
        "这是对 QQ 好友公开的说说：严禁提及私聊、私密称呼/老大/主人、内部系统/插件/模型/提示词、"
        "以及任何联系方式、账号或密钥。保留可公开的日常片段，只输出改写后的纯正文。"
    )
    parts = []
    facts = profile_line(profile)
    if facts:
        parts.append("角色资料：" + facts)
    extra = _clean(style, MAX_STYLE_CHARS)
    if extra:
        parts.append("口吻参考：" + extra)
    parts.append("原草稿：\n" + str(text or "").strip())
    parts.append("改写要求：去掉所有私聊称呼、内部术语与敏感信息，保留自然公开的生活感，只输出正文。")
    return {"system": system, "prompt": "\n\n".join(parts)}


def build_concise_trim_request(text: str, *, profile=None, style="", cadence: CadenceGuidance | None = None):
    """Build a single-shot concise rewrite prompt when post-draft screening flags an essay."""
    guidance = cadence or cadence_profile(())
    target_band = (
        "12 到 35 字" if guidance.mode == "short_fragment" else "20 到 75 字"
    )
    system = (
        "你在帮角色把一段写得像 AI 小作文或日记总结的 QQ 空间草稿改短、改自然。"
        "严格保留草稿里真实发生的事件与细节，绝不编造新事件、不提 AI 或提示词，"
        "去掉抒情套话、总结升华和多余铺垫，只输出改写后的空间说说正文。"
    )
    parts = []
    facts = profile_line(profile)
    if facts:
        parts.append("角色资料：" + facts)
    extra = _clean(style, MAX_STYLE_CHARS)
    if extra:
        parts.append("口吻参考：" + extra)
    parts.append("原草稿：\n" + str(text or "").strip())
    parts.append(
        f"改写要求：压到 {target_band}，像真人随手发 QQ 空间的口语片段。"
        + guidance.opener_hint
        + " 只输出正文，不要引号、标题、Markdown 或解释。"
    )
    return {"system": system, "prompt": "\n\n".join(parts)}


def _slot_instruction(slot: LengthSlot, *, can_image: bool) -> str:
    if slot.slot_id == "photo_only" and can_image:
        return (
            "本条档位【纯图留白】：优先配图且 text 留空字符串 \"\"（不写正文，让画面自己说话）；"
            "同时在 fallback_text 写一句 5 到 18 字的极短备用文案，仅在配图失败时兜底。"
        )
    if slot.slot_id == "micro":
        return "本条档位【极短一句】：只写 1 句（约 4 到 18 字）随口碎念或照片点睛注脚，点到为止。"
    if slot.slot_id == "brief":
        return "本条档位【日常短句】：写 1 到 2 句（约 16 到 45 字），只抓 1 个具体小切面或情绪，不要铺垫和总结。"
    if slot.slot_id == "medium":
        return "本条档位【偶发略长】：最多 3 句（约 35 到 75 字），自然说完一件事就收口，禁止四段式作文总结。"
    return "本条档位【完整叙事】：写 60 到 140 字的第一人称生活动态，具体、有生活感。"


def build_request(profile, diary, *, now, style="", recent_publish_texts=(),
                  recent_publish_events=(),
                  activities=(), schedules=(), album_candidates=(), can_generate_image=False,
                  style_preset="natural_feed", slot=None, allow_photo_only=False,
                  timezone_name=None, emotional_spill_hint=""):
    """Build the life-publish drafting prompt (plain text or event-matched image+text plan)."""
    at = normalize_utc(now, field="qzone life publish clock")
    preset = str(style_preset or "natural_feed").strip()
    if preset not in STYLE_PRESETS:
        preset = "natural_feed"
    album_block = _album_block(album_candidates)
    can_image = bool(can_generate_image or album_block)
    if isinstance(slot, LengthSlot):
        active_slot = slot
    elif isinstance(slot, str) and slot in LENGTH_SLOTS:
        active_slot = LENGTH_SLOTS[slot]
    elif preset == "classic_diary":
        active_slot = LENGTH_SLOTS["long"]
    elif preset == "minimal_photo":
        active_slot = LENGTH_SLOTS["micro"]
    else:
        active_slot = LENGTH_SLOTS["brief"]
    if active_slot.slot_id == "photo_only" and not (can_image and allow_photo_only):
        active_slot = LENGTH_SLOTS["micro"]

    if preset == "classic_diary":
        system = ("你就是这个人，用自己的口吻写 QQ 空间说说。QQ 空间是对好友公开的动态，不是私密日记；"
                  "只写可公开的真实日常、感受和观察，严禁提及私聊、私密称呼/老大/主人、联系方式或密钥，"
                  "不编造没有发生的事，不提 AI、模型、插件或提示词，"
                  "不写系统说明，不把计划写成已经发生。")
    else:
        system = ("你就是这个人，正在用手机随手发一条自己的 QQ 空间说说。\n"
                  "QQ 空间是给好友列表看的随手切片，不是私密日记，也不是语文作文。\n"
                  "严禁提及私聊、私密称呼/老大/主人、联系方式或密钥；"
                  "只取材于你真实经历或正在进行的日常，不编造未发生的事，不提 AI、模型、插件或提示词，"
                  "不写系统说明，不把未发生的计划写成已发生。")

    system += (
        '\n一句小事也值得分享。先核对有没有一个真实、新鲜、可以公开的细节。'
        '如果只有空泛心情、例行作息、未发生的计划、私密内容或已发过的同一件事，'
        '直接返回 {"skip":true}，无需配图或凑文案。此时优先使用这个格式。'
    )
    from companion_v2.sources.privacy import redact_public_text

    facts = profile_line(profile)
    voice = voice_block(profile)
    fragments = []
    if facts:
        fragments.append("角色资料：" + facts)
    if voice:
        fragments.append("本人语气与表达习惯（保持角色真实口吻与标点习惯，不要照抄示例原句）：\n" + voice)
    spill = _clean(emotional_spill_hint, 160)
    if spill:
        fragments.append("当前微妙心绪（可选自然带出，不指名道姓、不搬运私聊原话）：" + spill)
    activity_block = _activities_block(activities, timezone_name=timezone_name)
    if activity_block:
        fragments.append("最近生活活动（按最新时间倒序，优先取材近期新鲜动态；completed/active 为真实经历或正在进行；planned/paused/cancelled 未完成，不要写成已完成）：\n" + activity_block)
    memory = _diary_block(diary)
    if memory:
        memory = redact_public_text(memory)
        if preset == "classic_diary":
            fragments.append(
                "最近日记（仅作补充生活素材，不要照抄，不要提到日记本身，并默认过滤私聊、私密称呼与敏感信息）：\n"
                + memory
            )
        else:
            fragments.append(
                "最近生活线索（来自最近日记，仅作辅助事实参考，严禁把日记缩写或改写成小作文；"
                "只挑其中【1 个极小切面】即可，不要把多件事串在一起；"
                "私聊里过于私密的撒娇/称呼/调试细节默认过滤，不要搬到公开空间）：\n" + memory
            )
    schedule_block = _schedules_block(schedules)
    if schedule_block:
        fragments.append("角色近期日程安排（仅作时间背景，只有日记或实际活动确认的经历才能写，未发生的计划不能当作事实）：\n" + schedule_block)
    recent_block = _recent_posts_block(recent_publish_texts)
    if recent_block:
        fragments.append("最近已经发过的说说（请避开重复的话题、句式和用词，写点新的日常）：\n" + recent_block)
    recent_events_block = _recent_events_block(recent_publish_events)
    if recent_events_block:
        fragments.append(
            "最近已发说说对应的事件概要（仅用于查重，含留白和纯图）：同一件事只写实质新进展，"
            "次日日记回顾、换说法或换张图都不算新事件。\n"
            + recent_events_block
        )
    if album_block:
        fragments.append("当前角色相册尚未发过空间的可用图片（只有和选定事件贴合时才选用，不要硬凑）：\n" + album_block)
    local_now = at.astimezone(_resolve_timezone(timezone_name)) if timezone_name else at.astimezone()
    fragments.append("现在是 " + local_now.strftime("%Y-%m-%d %H:%M"))

    if preset != "classic_diary":
        cadence = cadence_profile(recent_publish_texts, now=at)
        fragments.append(
            "空间节奏建议（反小作文）：素材适合时，可尝试" + cadence.length_hint
            + "。篇幅以本条档位和角色设定为准。" + cadence.opener_hint
        )
        fragments.append(
            "自然社交动态写作护栏：\n"
            "1. 禁止四段式作文结构：不要写「时间天气铺垫 → 经过 → 心理感悟 → 金句总结」。\n"
            "2. 禁止自我解说人设：严禁写「嘴上……心里其实……」「虽然口是心非但……」「……其实也不赖」「……最像话」等替读者翻译自己心情的句子。\n"
            "3. 图文互补不复述：如果配图，画面里已经呈现的景物或动作不要再用文字重复解说，文字只留一句情绪、吐槽或干脆留白。\n"
            "4. 标点与呼吸感：遵循角色平时的标点习惯；允许用 1 个换行自然断开两句。"
        )

    slot_note = _slot_instruction(active_slot, can_image=can_image)
    if can_image:
        sources = []
        if can_generate_image:
            sources.append("generate（为同一个事件生成一张同场景配图）")
        if album_block:
            sources.append("album（从上面相册挑一张与同一个事件贴合的既有图片）")
        sources.append("none（不配图，仅发纯文字）")
        text_field_hint = (
            "按上面篇幅档位写的空间说说正文（允许配图发纯图时可留空字符串 \"\"）"
            if allow_photo_only
            else "按上面篇幅档位写的空间说说正文"
        )
        fragments.append(
            "请先从上面的日记或生活活动中挑一个具体且真实发生/正在经历的时刻，"
            "围绕这【同一个事件】决定是否配图（" + "、".join(sources) + "），确保文案与配图画面互补一致。\n"
            + slot_note + "\n"
            "只输出一个 JSON 对象，不要 Markdown 代码块或额外解释，字段固定为：\n"
            '{"event_summary":"60字内写清这次发生的具体事情或新进展，纯图也填写","text":"' + text_field_hint + '",'
            '"fallback_text":"当 text 留空发纯图时，填一句5到18字的极短备用文案，以防配图失败；否则留空",'
            '"image_source":"' + ("generate|album|none" if (can_generate_image and album_block)
                                  else "generate|none" if can_generate_image else "album|none") + '",'
            '"album_image_id":"选用 album 时填上面的 image_id，否则留空",'
            '"image_prompt":"选用 generate 时填同场景画面描述（不含文字水印或隐私信息），否则留空",'
            '"include_character":false}\n'
            "注意：只有角色本人需要出现在画面里（如散步、读书、自拍）时 include_character 才填 true，纯景物或静物填 false。"
        )
    else:
        fragments.append(
            slot_note + "\n"
            '第一人称，具体、自然。只输出一个 JSON 对象，不要 Markdown 或解释。\n'
            '{"event_summary":"60字内写清这次发生的具体事情或新进展","text":"说说正文，不带标题或话题标签"}'
        )

    # User custom life_publish_style_prompt is placed LAST so it holds highest style priority.
    extra = _clean_multiline(style, MAX_STYLE_CHARS)
    if extra:
        fragments.append(
            "【最高风格优先级 · 用户自定义表达风格参考（优先遵循这里的口吻、句长偏好、标点习惯与表达禁忌；"
            "不改变事实、授权与输出格式约束）】\n" + extra
        )
    return {"system": system, "prompt": "\n\n".join(fragments)}


def parse_draft(text, *, allow_empty=False, max_chars=MAX_TEXT_CHARS):
    """Strip fences/quotes, preserve up to 2 natural newlines, and enforce the char limit."""
    value = str(text or "").strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    for opening, closing in (('"', '"'), ("'", "'"), ("“", "”"), ("‘", "’")):
        if len(value) >= 2 and value.startswith(opening) and value.endswith(closing):
            value = value[1:-1].strip()
            break
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    lines = [line.strip() for line in normalized.split("\n") if line.strip()]
    if len(lines) > 3:
        lines = lines[:2] + [" ".join(lines[2:])]
    value = "\n".join(lines).strip()
    if not value:
        if allow_empty:
            return ""
        raise ValueError("empty draft")
    if len(value) > max_chars:
        raise ValueError("draft exceeds the public text limit")
    return value


def _strip_json_fences(raw):
    value = str(raw or "").strip()
    if value.startswith("```"):
        value = value.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    return value


def parse_plan(raw, *, allowed_album_ids=(), allow_generate=False, allow_photo_only=False):
    """Parse structured image+text JSON draft, supporting photo-only + fallback_text cleanly."""
    stripped = _strip_json_fences(raw)
    try:
        data = json.loads(stripped)
    except (TypeError, ValueError):
        data = None
    if isinstance(data, dict) and data.get("skip") is True:
        return LifeDraft(text="", skipped=True)
    if isinstance(data, dict) and "text" in data:
        event_summary = _clean(data.get("event_summary"), 200)
        image_source = str(data.get("image_source") or "none").strip().lower()
        album_image_id = str(data.get("album_image_id") or "").strip()
        image_prompt = _clean(data.get("image_prompt"), MAX_IMAGE_PROMPT_CHARS)
        include_character = data.get("include_character") is True
        allowed = {str(item).strip() for item in (allowed_album_ids or ()) if str(item).strip()}

        resolved_source = "none"
        resolved_album = ""
        resolved_prompt = ""
        if image_source == "album" and album_image_id in allowed:
            resolved_source = "album"
            resolved_album = album_image_id
            resolved_prompt = image_prompt
        elif image_source in ("album", "generate") and allow_generate and image_prompt:
            resolved_source = "generate"
            resolved_prompt = image_prompt

        try:
            fallback_text = parse_draft(data.get("fallback_text"), allow_empty=True)
        except ValueError:
            fallback_text = ""

        can_be_empty = bool(allow_photo_only and resolved_source in ("album", "generate"))
        text = parse_draft(data.get("text"), allow_empty=True)
        if not text:
            if can_be_empty:
                pass
            elif fallback_text:
                text = fallback_text
            else:
                raise ValueError("empty draft")

        return LifeDraft(
            text=text,
            event_summary=event_summary,
            image_source=resolved_source,
            album_image_id=resolved_album,
            image_prompt=resolved_prompt,
            include_character=include_character if resolved_source != "none" else False,
            fallback_text=fallback_text,
        )
    if stripped.startswith("{"):
        raise ValueError("incomplete structured life draft")
    return LifeDraft(text=parse_draft(raw))


__all__ = ["ATTEMPT_KEY", "Decision", "KIND", "LENGTH_RHYTHMS", "LENGTH_SLOTS", "LengthSlot",
           "LifeDraft", "MAX_STYLE_CHARS", "MAX_TEXT_CHARS", "SCENE", "STYLE_PRESETS", "TOPIC",
           "TOPIC_CONFIDENCE", "build_request", "choose_length_slot", "decide", "operation_key",
           "parse_draft", "parse_plan", "profile_line", "publish_preflight_reason", "should_attempt",
           "retry_interval", "review_due",
           "CadenceGuidance", "RETRY_KEY", "build_concise_trim_request", "cadence_profile",
           "has_material_delta", "looks_like_ai_diary_essay", "material_fingerprint", "voice_block"]
