"""兴趣画像：把「打算多看点 / 少看点」落成一份可编辑、可解释的数据。

改编自 astrbot_plugin_bili_scroll 的 ``core/taste_profile.py``（同作者，AGPL），
去掉了对宿主 ``_load_json`` / ``_save_json`` / ``_get_system_prompt`` 的依赖：
这里直接对一个固定的 json 文件读写，路径由调用方给（bili 扩展的 data_dir）。

和观看记录的关系要分清：

- ``bili_watch_records.preference_signals`` 记的是「**看过**什么」，是既成事实；
- 这份画像记的是「**打算**多看点 / 少看点」，是给人改的意向。

两者不互相覆盖。口味页的分区统计是从记录实时算的，不读这个文件。
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

PROFILE_VERSION = 1
"""画像文件结构版本；升级结构时在读取处做兼容。"""

MAX_INTERESTS = 20
MAX_DISLIKES = 10
MAX_SEEDS = 12
MAX_TOPIC_LEN = 40
MAX_EVIDENCE_LEN = 120
MAX_SEED_LEN = 40

SIGNAL_TYPES = ("theme", "up", "partition", "other")
"""``theme`` 题材、``up`` UP 主、``partition`` 分区、``other`` 说不清的一律归这里。"""

DEFAULT_WEIGHT = 0.5
"""模型没给权重时的默认值；权重只影响排序，不参与硬过滤。"""

PROFILE_FILE = "taste_profile.json"


class TasteProfileError(ValueError):
    """画像相关错误：结构不合法，或文件读不出来。"""


def empty_profile() -> dict[str, Any]:
    """一份空画像。``generated_at`` 为空表示还没生成过。"""
    return {
        "version": PROFILE_VERSION,
        "source": "",
        "generated_at": "",
        "interests": [],
        "dislikes": [],
        "explore_seeds": [],
    }


def _clean_text(value: Any, limit: int) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def _clean_weight(value: Any) -> float:
    try:
        weight = float(value)
    except (TypeError, ValueError):
        return DEFAULT_WEIGHT
    if weight != weight:  # NaN
        return DEFAULT_WEIGHT
    return max(0.0, min(1.0, weight))


def _clean_type(value: Any) -> str:
    text = str(value or "").strip().lower()
    return text if text in SIGNAL_TYPES else "other"


def _clean_entries(value: Any, limit: int) -> list[dict[str, Any]]:
    """清洗一组 {topic,type,weight,evidence}，按 topic 去重并保留首次出现顺序。"""
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in value if isinstance(value, list) else []:
        if isinstance(item, str):
            item = {"topic": item}
        if not isinstance(item, dict):
            continue
        topic = _clean_text(item.get("topic") or item.get("value"), MAX_TOPIC_LEN)
        if not topic:
            continue
        key = topic.casefold()
        if key in seen:
            continue
        seen.add(key)
        result.append({
            "topic": topic,
            "type": _clean_type(item.get("type")),
            "weight": _clean_weight(item.get("weight", DEFAULT_WEIGHT)),
            "evidence": _clean_text(item.get("evidence"), MAX_EVIDENCE_LEN),
        })
        if len(result) >= limit:
            break
    return result


def _clean_seeds(value: Any) -> list[str]:
    """探索种子统一成纯字符串。

    旧版本的画像把这个字段写成了 ``{topic, weight, evidence}`` 结构，而且落盘
    时被 ``str()`` 成了字面量——文件里看到的是 ``"{'topic': '…'"`` 这种截断字符串，
    不是 dict。直接展示会把整坨花括号端给用户，所以两种情况都还原成 topic。
    """
    result: list[str] = []
    for item in value if isinstance(value, list) else []:
        if isinstance(item, dict):
            item = item.get("topic") or item.get("value") or ""
        text = _clean_text(item, MAX_SEED_LEN)
        if text.startswith("{"):
            matched = re.search(r"""['"]?(?:topic|value|name)['"]?\s*:\s*['"]([^'"]+)['"]""", text)
            if matched:
                text = _clean_text(matched.group(1), MAX_SEED_LEN)
        if text and text.casefold() not in {seed.casefold() for seed in result}:
            result.append(text)
        if len(result) >= MAX_SEEDS:
            break
    return result


def normalize_profile(data: Any, *, source: str | None = None) -> dict[str, Any]:
    """把任意输入整成合法画像；非法字段一律丢弃而不是抛错。

    读磁盘和接前端提交都走这里，保证两条路径得到同一种结构。
    """
    value = data if isinstance(data, dict) else {}
    return {
        "version": PROFILE_VERSION,
        "source": _clean_text(source if source is not None else value.get("source"), 32),
        "generated_at": _clean_text(value.get("generated_at"), 32),
        "interests": _clean_entries(value.get("interests"), MAX_INTERESTS),
        "dislikes": _clean_entries(value.get("dislikes"), MAX_DISLIKES),
        "explore_seeds": _clean_seeds(value.get("explore_seeds")),
    }


def profile_path(root: Any) -> Path:
    return Path(root) / PROFILE_FILE


def load_profile(root: Any) -> dict[str, Any]:
    """读当前画像；文件不存在或损坏都返回空画像，不抛错。"""
    path = profile_path(root)
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty_profile()
    return normalize_profile(raw)


def save_profile(root: Any, data: Any, *, source: str = "manual") -> dict[str, Any]:
    """保存画像并回读；返回落盘后的结构。

    先写临时文件再 ``replace``：中途失败不会把原画像截断成半份。
    """
    profile = normalize_profile(data, source=source)
    profile["generated_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    path = profile_path(root)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # 不能用 with_suffix(".json.tmp")：Path 只接受单后缀，".json.tmp" 会
        # 抛 ValueError: Invalid suffix。直接拼文件名最稳。
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(json.dumps(profile, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
        temporary.replace(path)
    except OSError as error:
        raise TasteProfileError("画像写入失败：" + str(error)) from error
    return profile


def profile_prompt_block(profile: dict[str, Any]) -> str:
    """把画像压成一段给模型看的文字；空画像返回空字符串。"""
    interests = profile.get("interests") or []
    dislikes = profile.get("dislikes") or []
    if not interests and not dislikes:
        return ""
    lines = []
    if interests:
        ranked = sorted(interests, key=lambda item: item.get("weight", 0), reverse=True)
        topics = "、".join(str(item.get("topic") or "") for item in ranked if item.get("topic"))
        if topics:
            lines.append("- 多留意：" + topics)
    if dislikes:
        topics = "、".join(str(item.get("topic") or "") for item in dislikes if item.get("topic"))
        if topics:
            lines.append("- 少看或不看：" + topics)
    seeds = profile.get("explore_seeds") or []
    if seeds:
        lines.append("- 可试探的新方向：" + "、".join(str(seed) for seed in seeds))
    return "\n".join(lines)


def summarize_prompt(persona_text: str) -> str:
    """从人设推断偏好的提示词。只让模型做「推断」，每条都要给依据。"""
    return f"""下面是一个 B站 角色的设定。请据此推断「她刷 B站 时大概会喜欢看什么」，只输出 JSON，不要解释。

要求：
- interests 写 8~15 条：每条是一个能直接提交给 B站搜索框的具体题材、作品类型、UP 类型或分区名；
- dislikes 写 2~6 条：只写设定里明确排斥、或与她的性格明显冲突的东西；
- explore_seeds 写 4~8 条：设定里没提、但符合她气质、值得试一次的方向；
- 每条都要有 evidence，引用设定里的原话或具体特征；找不到依据的条目不要写；
- 不要因为「她不熟悉某个领域」就把它写成不喜欢；
- weight 取 0~1，表示你有多确定，不是「重要性」。

角色设定：
{persona_text[:1800]}

JSON 格式：
{{"interests":[{{"topic":"","type":"theme|up|partition|other","weight":0.8,"evidence":""}}],"dislikes":[],"explore_seeds":[""]}}"""


def _extract_json_object(text: str) -> str:
    """从模型输出里捞出那个 JSON 对象。

    模型经常在 JSON 前后加一句「好的，这是结果：」或者包一层 ```json。
    直接从第一个左花括号切到最后一个右花括号，比正则可靠。
    """
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise TasteProfileError("模型没有返回 JSON 对象")
    return text[start:end + 1]


async def summarize_from_host(host: Any) -> dict[str, Any]:
    """调用模型从人设总结一版候选画像。

    **不落盘**：调用方拿到结果后自己决定要不要覆盖（前端就是「用这版」按钮）。
    模型走宿主已经配好的对话模型，不额外要求用户配一个。
    """
    getter = getattr(host, "_get_system_prompt", None)
    if not callable(getter):
        raise TasteProfileError("当前实例读不到角色人设")
    persona_text = str(await getter() or "").strip()
    if not persona_text:
        raise TasteProfileError("读不到人设内容，请先在 AstrBot 里设置角色人设")

    caller = getattr(host, "_generation_llm_call", None) or getattr(host, "_llm_call", None)
    if not callable(caller):
        raise TasteProfileError("当前实例没有可用的模型调用入口")
    raw = await caller(summarize_prompt(persona_text), max_tokens=1200)
    if not raw:
        # 宿主的调用层会把异常吞成空串，但会把原因记在 _last_llm_error 上。
        # 带上它，否则用户只能看到「没有返回内容」这种没法行动的提示。
        detail = str(getattr(host, "_last_llm_error", "") or "").strip()
        hint = f"（{detail[:120]}）" if detail else "，可稍后重试"
        raise TasteProfileError("模型没有返回内容" + hint)

    try:
        data = json.loads(_extract_json_object(str(raw)))
    except TasteProfileError:
        raise
    except Exception as exc:  # noqa: BLE001 - 模型输出不可控，统一转成可读错误
        raise TasteProfileError(f"模型输出不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise TasteProfileError("模型输出的 JSON 不是对象")

    profile = normalize_profile(data, source="persona")
    if not profile["interests"]:
        raise TasteProfileError("模型没有给出任何兴趣条目，换个模型或补充人设后重试")
    return profile