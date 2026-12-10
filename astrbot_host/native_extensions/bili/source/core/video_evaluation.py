"""Strict video-evaluation schema and preference-signal normalization."""
from __future__ import annotations

import json
import math
from typing import Any


PREFERENCE_TYPES = {
    "up", "partition", "work", "character", "food", "theme", "music",
    "game", "technology", "activity", "location", "other",
}
PREFERENCE_POLARITIES = {"like", "dislike", "fatigue", "curious"}
MOODS = {"开心", "平静", "无聊", "感动", "好笑", "震撼", "困惑"}
EVALUATION_KEYS = {
    "score", "score_reason", "comment", "mood", "review", "want_follow",
    "recommend_owner", "recommend_reason", "partition", "preference_signals",
    "search_keywords",
}
SIGNAL_KEYS = {"type", "value", "polarity", "strength", "evidence"}


class VideoEvaluationError(ValueError):
    pass


def _text(value: Any, field: str, limit: int, *, empty=True, clip=False) -> str:
    """校验并归一化一个文本字段。

    ``clip=True`` 用于自由文本字段：超长就截到上限，不判失败。这些字段下游本来
    就按更短的长度展示（``_clip_media_text``）或发进 B站 评论，为几个字把整条评价
    连同已下载分析的视频一起丢掉不划算（2026-11-24 实测 score_reason 超 120 字
    导致整条作废）。枚举类字段（mood / type / polarity）仍保持严格。
    """
    if not isinstance(value, str):
        raise VideoEvaluationError(f"{field}_must_be_string")
    value = value.strip()
    if not empty and not value:
        raise VideoEvaluationError(f"{field}_empty")
    if len(value) > limit:
        if not clip:
            raise VideoEvaluationError(f"{field}_too_long")
        value = value[:limit].rstrip()
    return value


def _extract_json_object(text):
    """从任意文本里取第一个配对完整的 ``{...}``。

    模型经常在 JSON 前后夹一句前言/思考过程（实测 4545 字符的响应在第 0 位就
    不是 ``{``），整段 ``json.loads`` 必然失败，把本来有效的评分整条丢掉。
    """
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for index in range(start, len(text)):
            char = text[index]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
                continue
            if char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    return text[start:index + 1]
        start = text.find("{", start + 1)
    return ""


def parse_video_evaluation(raw: str) -> dict[str, Any]:
    text = str(raw or "").strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3].strip()
    elif text.startswith("```") and text.endswith("```"):
        text = text[3:-3].strip()
    try:
        value = json.loads(text)
    except (TypeError, ValueError):
        # 夹带前言时先取出第一个完整对象再试；仍失败才判 invalid_json。
        candidate = _extract_json_object(text)
        try:
            value = json.loads(candidate) if candidate else None
        except (TypeError, ValueError):
            value = None
        if not isinstance(value, dict):
            raise VideoEvaluationError("invalid_json") from None
    if not isinstance(value, dict) or set(value) != EVALUATION_KEYS:
        raise VideoEvaluationError("evaluation_schema_mismatch")

    score = value.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        raise VideoEvaluationError("score_must_be_number")
    score = round(float(score), 1)
    if not math.isfinite(score) or not 1.0 <= score <= 10.0:
        raise VideoEvaluationError("score_out_of_range")
    score_reason = _text(value.get("score_reason"), "score_reason", 120, empty=False, clip=True)
    comment = _text(value.get("comment"), "comment", 80, clip=True)
    mood = _text(value.get("mood"), "mood", 10, empty=False)
    if mood not in MOODS:
        raise VideoEvaluationError("invalid_mood")
    review = _text(value.get("review"), "review", 180, empty=False, clip=True)
    partition = _text(value.get("partition"), "partition", 30, clip=True)
    want_follow = value.get("want_follow")
    recommend_owner = value.get("recommend_owner")
    if not isinstance(want_follow, bool) or not isinstance(recommend_owner, bool):
        raise VideoEvaluationError("boolean_field_invalid")
    recommend_reason = _text(
        value.get("recommend_reason"), "recommend_reason", 80, clip=True
    )
    if recommend_owner and not recommend_reason:
        raise VideoEvaluationError("owner_recommendation_needs_reason")
    if not recommend_owner and recommend_reason:
        raise VideoEvaluationError("owner_reason_without_recommendation")

    raw_signals = value.get("preference_signals")
    if not isinstance(raw_signals, list) or len(raw_signals) > 5:
        raise VideoEvaluationError("preference_signals_schema_mismatch")
    signals = []
    seen_signals = set()
    for item in raw_signals:
        if not isinstance(item, dict) or set(item) != SIGNAL_KEYS:
            raise VideoEvaluationError("preference_signal_schema_mismatch")
        signal_type = str(item.get("type") or "").strip().lower()
        polarity = str(item.get("polarity") or "").strip().lower()
        if signal_type not in PREFERENCE_TYPES:
            raise VideoEvaluationError("invalid_preference_type")
        if polarity not in PREFERENCE_POLARITIES:
            raise VideoEvaluationError("invalid_preference_polarity")
        signal_value = _text(item.get("value"), "preference_value", 50, empty=False, clip=True)
        strength = item.get("strength")
        if isinstance(strength, bool) or not isinstance(strength, (int, float)):
            raise VideoEvaluationError("preference_strength_must_be_number")
        strength = round(float(strength), 2)
        if not 0.0 <= strength <= 1.0:
            raise VideoEvaluationError("preference_strength_out_of_range")
        evidence = _text(item.get("evidence"), "preference_evidence", 100, empty=False, clip=True)
        dedupe_key = (signal_type, signal_value.casefold(), polarity)
        if dedupe_key in seen_signals:
            continue
        seen_signals.add(dedupe_key)
        signals.append({
            "type": signal_type, "value": signal_value, "polarity": polarity,
            "strength": strength, "evidence": evidence,
        })

    raw_keywords = value.get("search_keywords")
    if not isinstance(raw_keywords, list) or len(raw_keywords) > 5:
        raise VideoEvaluationError("search_keywords_schema_mismatch")
    keywords = []
    for item in raw_keywords:
        keyword = _text(item, "search_keyword", 40, empty=False, clip=True)
        if keyword not in keywords:
            keywords.append(keyword)

    return {
        "score": score, "score_reason": score_reason, "comment": comment,
        "mood": mood, "review": review, "want_follow": want_follow,
        "recommend_owner": recommend_owner, "recommend_reason": recommend_reason,
        "partition": partition, "preference_signals": signals,
        "search_keywords": keywords,
    }


VIDEO_EVALUATION_SCHEMA_PROMPT = """只输出一个完整JSON对象，不要Markdown、解释或额外字段：
{"score":<1-10 的一位小数>,"score_reason":"评分理由","comment":"评论区短句或空字符串","mood":"开心|平静|无聊|感动|好笑|震撼|困惑","review":"个人感想","want_follow":false,"recommend_owner":false,"recommend_reason":"","partition":"实际分区","preference_signals":[{"type":"up|partition|work|character|food|theme|music|game|technology|activity|location|other","value":"具体对象","polarity":"like|dislike|fatigue|curious","strength":0.0,"evidence":"本视频中的具体依据"}],"search_keywords":["以后真能拿去B站搜索的具体词"]}
score是自己的观感；recommend_owner表示自己是否真想分享这次发现，不要求与主人的爱好相同。推荐理由写具体看点，不把自己的喜欢说成对方的喜欢。
字数上限（超出会被截断）：score_reason 120、comment 80、review 180、recommend_reason 80、partition 30；
每个 search_keywords 词 40、preference value 50、evidence 100。
最多5个喜好信号和5个搜索词，宁缺毋滥。不要只写“动漫”“游戏”这种过宽词；优先作品、人物、作者、菜名、歌手、技术、活动或具体主题。一次高分只代表本次信号，不要声称已形成永久喜好。喜好信号只记录本次具体感受，不照抄人设或把主人的爱好写成自己的。"""
