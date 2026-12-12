"""Metadata catalog for full-site search and global feature overview.

Automatically inspects `_conf_schema.json`, native extension schemas under
`astrbot_host/native_extensions/*/settings-schema.json`, and registered model
tasks so global search never drifts out of sync with backend schemas.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any

from companion_v2.system_prompts.catalog import ENTRIES as SYSTEM_PROMPT_ENTRIES


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
CONF_SCHEMA_PATH = PLUGIN_ROOT / "_conf_schema.json"
NATIVE_EXTENSIONS_ROOT = PLUGIN_ROOT / "astrbot_host" / "native_extensions"
SKILLS_ROOT = PLUGIN_ROOT / "skills"

NATIVE_EXTENSION_META: dict[str, dict[str, str]] = {
    "live": {
        "name": "直播与表演",
        "description": "连接 VTube Studio、直播间、OBS 和字幕，调整角色的表演。",
    },
    "reality": {
        "name": "现实触及",
        "description": "连接手机、摄像头和家居设备；在当前会话中按授权使用。",
    },
    "together": {
        "name": "一起房间",
        "description": "配置实时房间、语音、一起看和一起阅读。",
    },
}

# Common phrases that do not already appear in the prompt slot labels.
SYSTEM_PROMPT_ALIASES = {
    "voice_rules": ("pc_tts", "朗读标签", "语音格式"),
    "voice_drama": ("Drama 3", "表演指令", "方括号语气"),
    "voice_s3_pro": ("Fish Audio S3 Pro", "局部语气标签"),
    "reply_style": ("去 AI 味", "去AI味", "聊天风格", "防重复"),
    "reply_time_style": ("隔夜接话", "问候时间"),
    "contact_night_greeting": ("晚安问候", "晚安提示词"),
    "proactive_judge": ("发前复核", "人格自检"),
    "state_mood": ("情绪表达提示词",),
    "journal_dream": ("写梦境",),
}


# Canonical Chinese metadata for V2 model tasks (kept synchronized with model routing).
CANONICAL_MODEL_TASKS: tuple[dict[str, Any], ...] = (
    {"kind": "conversation.reply", "group": "对话", "label": "对话回复",
     "description": "AstrBot 核心回复与 V2 附加提示", "aliases": ["核心回复", "主链回复"]},
    {"kind": "conversation.poke_reply", "group": "对话", "label": "戳一戳回复",
     "description": "收到戳一戳时生成简短自然的回应", "aliases": ["拍一拍回复", "戳一戳模型"]},
    {"kind": "conversation.context_image_caption", "group": "对话", "label": "图片摘要",
     "description": "为已授权的历史图片提取可见内容", "aliases": ["历史图片摘要", "看图摘要"]},
    {"kind": "conversation.image_narration", "group": "对话", "label": "当前图片转述",
     "description": "为本轮已授权图片生成简短文字描述", "aliases": ["图片理解模型", "识图转述"]},
    {"kind": "conversation.video_narration", "group": "对话", "label": "原生视频转述",
     "description": "将原视频或压缩视频交给原生视频或视觉中转模型理解", "aliases": ["视频理解模型", "看视频"]},
    {"kind": "screen.interpretation", "group": "感知", "label": "屏幕解读",
     "description": "分析已授权截图与摄像头单帧，需要支持图片的模型", "aliases": ["看屏模型", "截图理解"]},
    {"kind": "conversation.image_review", "group": "感知", "label": "图片审核",
     "description": "检查群聊成图的可见内容", "aliases": ["群图审核", "生图审核"]},
    {"kind": "reality.text", "group": "感知", "label": "现实提醒文案",
     "description": "现实提醒、唤醒回执和短回复的文字生成", "aliases": ["闹钟文案", "叫醒文案"]},
    {"kind": "proactive.plan", "group": "主动与整理", "label": "主动联系规划",
     "description": "双阶段模式下判断时机并整理新回合切口", "aliases": ["主动规划模型"]},
    {"kind": "proactive.compose", "group": "主动与整理", "label": "主动联系写作",
     "description": "按所选方式生成主动消息正文", "aliases": ["主动消息写作"]},
    {"kind": "proactive.judge", "group": "主动与整理", "label": "主动联系复核",
     "description": "复核主动消息是否符合当前人格与来源", "aliases": ["主动消息复核"]},
    {"kind": "memory.reflect", "group": "主动与整理", "label": "事实整理",
     "description": "从已授权素材整理认识", "aliases": ["记忆反思模型", "事实反思"]},
    {"kind": "calendar.plan", "group": "生活与成长", "label": "日程规划",
     "description": "基于已有目标规划下一步", "aliases": ["日程模型", "作息规划"]},
    {"kind": "role.state.maintain", "group": "生活与成长", "label": "角色状态",
     "description": "维护角色的连续生活状态", "aliases": ["状态维护模型"]},
    {"kind": "role.reading.consume", "group": "生活与成长", "label": "阅读理解",
     "description": "阅读实际提供的原文", "aliases": ["读书模型", "书架阅读"]},
    {"kind": "role.growth.progress", "group": "生活与成长", "label": "成长进展",
     "description": "根据已完成确认提出进展", "aliases": ["技能成长模型", "技能", "skill", "skills"]},
    {"kind": "role.journal.diary", "group": "私人书写", "label": "日记",
     "description": "保存私人书写", "aliases": ["写日记模型"]},
    {"kind": "role.journal.dream", "group": "私人书写", "label": "梦境",
     "description": "保存梦境记录", "aliases": ["写梦境模型"]},
    {"kind": "role.journal.derive", "group": "私人书写", "label": "书写整理",
     "description": "整理已有文字素材", "aliases": ["素材整理"]},
    {"kind": "role.journal.select", "group": "私人书写", "label": "素材选择",
     "description": "选择本次书写素材", "aliases": ["日记选材"]},
    {"kind": "role.expression.learn", "group": "学习", "label": "表达学习",
     "description": "从当前会话的原始素材提炼表达规则", "aliases": ["语气学习模型"]},
    {"kind": "role.expression.review", "group": "学习", "label": "回复表达复核",
     "description": "发送前检查规则应用是否自然", "aliases": ["表达复核"]},
    {"kind": "role.expression.contact_review", "group": "学习", "label": "主动表达复核",
     "description": "主动消息发送前检查表达", "aliases": ["主动表达检查"]},
    {"kind": "role.self_review", "group": "学习", "label": "每日复盘",
     "description": "从近期执行记录提炼调整", "aliases": ["自我复盘模型", "每日反思"]},
    {"kind": "content.authoring.draft", "group": "内容工作", "label": "内容起草",
     "description": "根据用户要求与已有素材创作或续写作品", "aliases": ["创作起草", "写小说模型"]},
    {"kind": "image.prompt_authoring", "group": "内容工作", "label": "文生图文案与提示词润色",
     "description": "将场景意图润色为文生图提示词与画面文案，与地图伴侣共用可回退模型槽位",
     "aliases": ["生图提示词模型", "文生图润色", "提示词润色", "地图生图提示词", "image.prompt_authoring"]},
)

_CANONICAL_TASK_BY_KIND = {item["kind"]: item for item in CANONICAL_MODEL_TASKS}


def _live_group(key: str) -> tuple[str, str]:
    if re.match(r"^subtitle_", key):
        return "subtitle", "字幕与显示"
    if re.match(r"^mouth_", key):
        return "mouth", "语音嘴型"
    if re.match(r"^soullink_", key):
        return "soullink", "实时表演"
    if re.match(r"^(autonomous_l2d|l2d_)", key):
        return "l2d", "Live2D 表情"
    if re.match(r"^twitch_", key):
        return "twitch", "Twitch 直播"
    if re.match(r"^(obs_|l2dstudio_)", key):
        return "obs", "OBS 与推流"
    if re.match(r"^(private_companion_|live_memory_)", key):
        return "memory", "关系与直播记忆"
    if re.match(r"^(bilibili_|bili_live_|laplace_|part_id$|area_id$)", key):
        return "bilibili", "B站直播"
    return "connection", "连接与基本设置"


# Sections marked `invisible: true` in `_conf_schema.json` only so AstrBot's generic
# plugin settings form hides them in favour of Companion Cottage's dedicated WebUI
# editors (`storage-page.js`, `weather-source-page.js`, `perception-overview.js`).
WEBUI_EXPOSED_SECTIONS: frozenset[str] = frozenset({
    "storage",
    "weather",
    "service_balance",
})

# Extra Chinese/English search aliases attached directly to `_conf_schema.json` leaves.
PLUGIN_CONFIG_ALIASES: dict[str, tuple[str, ...]] = {
    "model.background_reasoning_policy": (
        "思考强度", "后台思考", "后台任务思考强度", "后台思考强度", "推理强度",
        "reasoning", "reasoning_policy", "background_reasoning_policy",
        "跟随模型提供商", "智能省流", "低思考省流", "关闭思考",
    ),
    "model.background_thinking_max_output_tokens": (
        "思考模型输出上限", "后台思考输出上限", "输出上限覆盖", "思考截断", "空回复",
        "thinking_output_cap", "background_thinking_max_output_tokens", "max_output_tokens",
    ),
    "qq_emoji_react.max_per_turn": (
        "贴表情", "表情上限", "单轮表情上限", "每轮贴表情", "无限贴表情", "不限制贴表情", "贴满表情", "qq_emoji_react",
    ),
    "qq_emoji_react.max_per_message": (
        "贴表情", "表情上限", "单条消息表情上限", "单消息表情数", "65001", "20个表情", "qq_emoji_react",
    ),
    "qq_emoji_react.max_messages_per_turn": (
        "贴表情", "跨消息贴表情", "批量贴表情", "近期消息贴表情", "qq_emoji_react",
    ),
    "qq_emoji_react.group_rate_limit_per_min": (
        "贴表情", "表情限频", "贴表情限频", "每分钟表情上限", "贴表情防风控", "关闭限频", "qq_emoji_react",
    ),
    "qq_emoji_react.pacing_min_ms": (
        "贴表情", "连贴间隔", "连贴最小间隔", "贴表情节奏", "点击间隔", "贴表情抖动", "qq_emoji_react",
    ),
    "qq_emoji_react.pacing_max_ms": (
        "贴表情", "连贴间隔", "连贴最大间隔", "贴表情节奏", "点击间隔", "贴表情抖动", "qq_emoji_react",
    ),
    "qq_emoji_react.allow_private": (
        "贴表情", "私聊贴表情", "私聊气泡表情", "私聊表情开关", "ActionFailed", "qq_emoji_react",
    ),
}


def _walk_schema_leaves(
    schema: dict[str, Any],
    *,
    prefix: str = "",
    section: str = "",
    section_title: str = "",
    section_hint: str = "",
    expose_invisible_sections: frozenset[str] = WEBUI_EXPOSED_SECTIONS,
    out: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    if out is None:
        out = []
    for key, raw in schema.items():
        if not isinstance(raw, dict):
            continue
        path = f"{prefix}.{key}" if prefix else key
        current_section = section or key
        expose_hidden = current_section in expose_invisible_sections
        if raw.get("invisible") is True and not expose_hidden:
            continue
        field_type = raw.get("type")
        if field_type == "object" and isinstance(raw.get("items"), dict):
            child_section = current_section
            child_title = str(raw.get("description") or raw.get("title") or key)
            child_hint = str(raw.get("hint") or section_hint or "")
            _walk_schema_leaves(
                raw["items"],
                prefix=path,
                section=child_section,
                section_title=child_title,
                section_hint=child_hint,
                expose_invisible_sections=expose_invisible_sections,
                out=out,
            )
            continue
        entry: dict[str, Any] = {
            "path": path,
            "section": current_section,
            "section_title": section_title or str(raw.get("description") or key),
            "section_hint": section_hint,
            "field": key,
            "label": str(raw.get("description") or raw.get("title") or key),
            "description": str(raw.get("description") or ""),
            "hint": str(raw.get("hint") or ""),
            "type": str(field_type or "string"),
            "default": raw.get("default") if isinstance(raw.get("default"), (bool, int, float)) else None,
        }
        extra_aliases = PLUGIN_CONFIG_ALIASES.get(path)
        if extra_aliases:
            entry["aliases"] = list(extra_aliases)
        out.append(entry)
    return out


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        parsed = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


@lru_cache(maxsize=4)
def _cached_plugin_schema_items(mtime_ns: int) -> tuple[dict[str, Any], ...]:
    _ = mtime_ns
    schema = _read_json(CONF_SCHEMA_PATH)
    return tuple(_walk_schema_leaves(schema))


def plugin_schema_visible_items() -> list[dict[str, Any]]:
    try:
        mtime_ns = CONF_SCHEMA_PATH.stat().st_mtime_ns
    except OSError:
        return []
    return [dict(item) for item in _cached_plugin_schema_items(mtime_ns)]


def _walk_extension_items(ext_id: str, schema: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []

    def visit(mapping: dict[str, Any], prefix: str, group_id: str, group_title: str) -> None:
        for key, raw in mapping.items():
            if not isinstance(raw, dict):
                continue
            path = f"{prefix}.{key}" if prefix else key
            if raw.get("invisible") is True:
                continue
            field_type = raw.get("type")
            if field_type == "object" and isinstance(raw.get("items"), dict):
                next_group = group_id or key
                next_title = str(raw.get("description") or raw.get("title") or key)
                visit(raw["items"], path, next_group, next_title)
                continue
            if "type" not in raw:
                continue
            if not group_id:
                gid, gtitle = _live_group(key) if ext_id == "live" else ("general", "基本设置")
            else:
                gid, gtitle = group_id, group_title
            items.append({
                "path": path,
                "group": gid,
                "group_title": gtitle,
                "label": str(raw.get("description") or raw.get("title") or key),
                "hint": str(raw.get("hint") or ""),
                "type": str(field_type or "string"),
            })

    visit(schema, "", "", "")
    return items


@lru_cache(maxsize=8)
def _cached_native_extension(ext_id: str, mtime_ns: int) -> dict[str, Any]:
    _ = mtime_ns
    schema_path = NATIVE_EXTENSIONS_ROOT / ext_id / "settings-schema.json"
    schema = _read_json(schema_path)
    meta = NATIVE_EXTENSION_META.get(ext_id, {"name": ext_id, "description": ""})
    items = _walk_extension_items(ext_id, schema)
    bool_count = sum(1 for item in items if item.get("type") == "bool")
    return {
        "id": ext_id,
        "name": meta["name"],
        "description": meta["description"],
        "field_count": len(items),
        "bool_count": bool_count,
        "items": items,
    }


def native_extension_schema_catalog() -> list[dict[str, Any]]:
    catalog: list[dict[str, Any]] = []
    for ext_id in sorted(NATIVE_EXTENSION_META):
        schema_path = NATIVE_EXTENSIONS_ROOT / ext_id / "settings-schema.json"
        if not schema_path.is_file():
            continue
        try:
            mtime_ns = schema_path.stat().st_mtime_ns
        except OSError:
            continue
        cached = _cached_native_extension(ext_id, mtime_ns)
        catalog.append({
            **cached,
            "items": [dict(item) for item in cached["items"]],
        })
    return catalog


def _read_config_bool(config: Any, dotted_path: str, default: Any) -> bool | None:
    if not isinstance(config, dict):
        return bool(default) if isinstance(default, bool) else None
    cursor: Any = config
    for part in dotted_path.split("."):
        if not isinstance(cursor, dict) or part not in cursor:
            return bool(default) if isinstance(default, bool) else None
        cursor = cursor[part]
    if isinstance(cursor, bool):
        return cursor
    return bool(default) if isinstance(default, bool) else None


def registered_model_tasks(controller: Any = None) -> list[dict[str, Any]]:
    """Return canonical + any dynamically registered runtime model tasks."""
    tasks: list[dict[str, Any]] = [dict(item) for item in CANONICAL_MODEL_TASKS]
    seen = {item["kind"] for item in tasks}
    session = None
    if controller is not None:
        session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
    router = getattr(getattr(session, "application", None), "router", None)
    profiles = getattr(router, "profiles", None)
    if isinstance(profiles, dict):
        for kind, profile in profiles.items():
            if not isinstance(kind, str) or not kind or kind in seen:
                continue
            seen.add(kind)
            canonical = _CANONICAL_TASK_BY_KIND.get(kind, {})
            caps = list(getattr(profile, "capabilities", ()) or ())
            tasks.append({
                "kind": kind,
                "group": canonical.get("group", "其他任务"),
                "label": canonical.get("label", kind),
                "description": canonical.get("description", "V2 已注册模型任务"),
                "capabilities": caps,
                "aliases": list(canonical.get("aliases", ())),
            })
    return tasks


def performance_tuning_catalog() -> list[dict[str, Any]]:
    """Return searchable metadata for performance profiles, tuning fields, and DB compaction."""
    from companion_v2.storage.tuning_config import PROFILE_CATALOG, TUNING_FIELDS

    entries: list[dict[str, Any]] = [
        {
            "key": "performance_tuning_profile",
            "label": "性能调优档位（自动 / 省内存 / 平衡 / 高性能 / 兼容稳妥）",
            "hint": "按本机内存与磁盘特点选择五档预设，支持硬件自动推荐、机械硬盘兼容与防爆内存保护。",
            "aliases": [
                "性能调优", "性能档位", "省内存", "低配机", "平衡推荐", "高性能",
                "兼容稳妥", "机械硬盘", "HDD", "NAS", "卡顿", "防卡顿",
                *[p.label for p in PROFILE_CATALOG],
                *[p.id for p in PROFILE_CATALOG],
            ],
            "target": "tuning",
        },
        {
            "key": "storage_database_health_compaction",
            "label": "数据库体检与一键瘦身",
            "hint": "查看主库与副库体积、空闲页与重复上下文占比，执行在线常规无损瘦身或全量深度重组释放空间。",
            "aliases": [
                "数据库瘦身", "数据库体检", "一键瘦身", "瘦身", "体检", "压缩",
                "释放空间", "清理空闲页", "VACUUM", "SQLite 瘦身", "重复上下文去重", "冷遥测归档",
            ],
            "target": "storage",
        },
    ]
    for spec in TUNING_FIELDS:
        entries.append({
            "key": spec.key,
            "label": spec.label,
            "hint": spec.effect_hint,
            "aliases": list(spec.aliases),
            "target": "tuning",
        })
    return entries


def _parse_skill_frontmatter(path: Path) -> tuple[str, str]:
    """Read safe YAML name/description from a built-in SKILL.md without external deps."""
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return "", ""
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        return "", ""
    name, desc = "", ""
    for line in lines[1:40]:
        if line.strip() == "---":
            break
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        k = key.strip().lower()
        v = val.strip().strip('"').strip("'")
        if k == "name" and not name:
            name = v
        elif k == "description" and not desc:
            desc = v
    return name, desc


def builtin_skills_catalog() -> list[dict[str, Any]]:
    """Discover built-in Agent Skills under ``skills/*/SKILL.md`` using relative paths only."""
    if not SKILLS_ROOT.is_dir():
        return []
    items: list[dict[str, Any]] = []
    for skill_file in sorted(SKILLS_ROOT.glob("*/SKILL.md")):
        if not skill_file.is_file():
            continue
        folder = skill_file.parent.name
        name, description = _parse_skill_frontmatter(skill_file)
        skill_id = name or folder
        rel_path = f"skills/{folder}/SKILL.md"
        items.append({
            "id": skill_id,
            "label": f"内置部署技能（{skill_id} / Agent Skill）",
            "description": description or "插件内置 Agent Skill 部署与配置指南。",
            "relative_path": rel_path,
            "aliases": [
                "skill", "skills", "技能", "内置技能", "agent skill",
                "部署技能", "部署指南", "SKILL.md", skill_id, folder,
            ],
        })
    return items


def laya_control_center_catalog() -> list[dict[str, Any]]:
    """Return canonical searchable metadata for Laya Control Center switches & thresholds."""
    return [
        {
            "key": "judge_enabled",
            "group": "decision.harassment",
            "section": "detect",
            "label": "防骚扰边界语义分诊（Laya / JEV）",
            "hint": "私聊入站四类边界语义分诊（友好玩笑不误拦，越界试探与明确骚扰按阶梯处置）。",
            "aliases": [
                "防骚扰", "骚扰拦截", "防骚扰语义判断", "边界语义分诊", "骚扰分诊",
                "judge_enabled", "laya", "jev", "决策模型", "Laya 防骚扰",
            ],
        },
        {
            "key": "judge_threshold",
            "group": "decision.harassment",
            "section": "detect",
            "label": "防骚扰判定灵敏度（语义分诊置信阈值）",
            "hint": "Laya 边界语义分诊触发拦截的最低置信度（0.05–0.99，默认 0.7）；数值越低越敏感，越高越保守。",
            "aliases": [
                "防骚扰", "骚扰阈值", "防骚扰阈值", "防骚扰判定灵敏度", "边界分诊阈值",
                "语义分诊阈值", "judge_threshold", "harassment.judge_threshold",
                "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "private_reply_decision_enabled",
            "group": "conversation.presentation",
            "section": "private_reply_decision",
            "label": "私聊决定是否回复 / 等待（私聊接话判断）",
            "hint": "收到纯文本私聊时复用 Laya 判断立即回复、短暂等待补充还是礼貌静默。",
            "aliases": [
                "私聊接话判断", "私聊决定是否回复", "私聊等待静默", "接话判断",
                "private_reply_decision_enabled", "private_reply_decision",
                "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "private_reply_decision_min_confidence",
            "group": "conversation.presentation",
            "section": "private_reply_decision",
            "label": "私聊接话判断 · 最低把握（等待与静默置信度）",
            "hint": "Laya 判定等待或静默所需的最低置信把握（0.50–1.00，默认 0.70）。",
            "aliases": [
                "私聊接话置信度", "最低把握", "等待静默置信度", "min_confidence",
                "private_reply_decision_min_confidence", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "private_reply_decision_wait_seconds",
            "group": "conversation.presentation",
            "section": "private_reply_decision",
            "label": "私聊接话判断 · 等待秒数（未说完额外等待）",
            "hint": "Laya 判断对方还没说完时额外等待补充的秒数（1–90 秒，默认 8 秒）。",
            "aliases": [
                "私聊未说完等待", "等待秒数", "接话等待秒数", "wait_seconds",
                "private_reply_decision_wait_seconds", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "private_reply_decision_max_silent_per_hour",
            "group": "conversation.presentation",
            "section": "private_reply_decision",
            "label": "私聊接话判断 · 每小时最多沉默次数",
            "hint": "单个私聊窗口每小时允许自动静默的上限（1–12 次，默认 3 次）。",
            "aliases": [
                "每小时最多沉默", "每小时静默上限", "私聊静默次数", "max_silent_per_hour",
                "private_reply_decision_max_silent_per_hour", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "followup_confidence_threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊连续接话置信阈值（0–100%）",
            "hint": "约束非点名群聊续接时的 Laya 行动概率门槛，0 为关闭，低于阈值改为旁听。",
            "aliases": [
                "连续接话阈值", "群聊连续接话置信阈值", "Laya 置信度",
                "followup_confidence_threshold", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "decision_fields.turn_state",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断是否说完（turn_state）",
            "hint": "判断对方是否完整表达、仍在补充中或暂不确定。",
            "aliases": ["判断是否说完", "turn_state", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.action",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断对话行为（action）",
            "hint": "判断回复、等待、静默、澄清或群聊插话。",
            "aliases": ["判断对话行为", "action", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.reply_intent",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断回复意图（reply_intent）",
            "hint": "判断回答、确认、追问、安慰、解释或总结。",
            "aliases": ["判断回复意图", "reply_intent", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.reply_style",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断表达风格（reply_style）",
            "hint": "判断简洁、自然、详细、认真或轻松。",
            "aliases": ["判断表达风格", "reply_style", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.reply_form",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断回复形式（reply_form）",
            "hint": "判断文字、语音、文字加语音或图片。",
            "aliases": ["判断回复形式", "reply_form", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.segment_mode",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断分段倾向（segment_mode）",
            "hint": "判断单条、自然分段或保持内容完整。",
            "aliases": ["判断分段倾向", "segment_mode", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
        {
            "key": "decision_fields.tool_need",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 核心分类维度 · 判断能力需求（tool_need）",
            "hint": "仅提供能力需求提示，不负责授权或发起工具。",
            "aliases": ["判断能力需求", "tool_need", "decision_fields", "核心分类维度", "laya", "jev", "决策模型"],
        },
    ]


def build_search_catalog(controller: Any = None) -> dict[str, Any]:
    """Build full searchable metadata payload without exposing secrets."""
    config = getattr(controller, "config", None) if controller is not None else None
    plugin_items = plugin_schema_visible_items()
    for item in plugin_items:
        # Expose live value ONLY for safe boolean toggles; never leak secrets/tokens/keys.
        if item.get("type") == "bool":
            item["current_value"] = _read_config_bool(config, item["path"], item.get("default"))
    extensions = native_extension_schema_catalog()
    tasks = registered_model_tasks(controller)
    return {
        "version": 1,
        "model_tasks": tasks,
        "plugin_config": plugin_items,
        "native_extensions": extensions,
        "performance_tuning": performance_tuning_catalog(),
        "builtin_skills": builtin_skills_catalog(),
        "laya_controls": laya_control_center_catalog(),
        "system_prompts": [
            {"key": entry.key, "label": entry.label, "group": entry.group,
             "description": entry.description, "aliases": list(SYSTEM_PROMPT_ALIASES.get(entry.key, ()))}
            for entry in SYSTEM_PROMPT_ENTRIES
        ],
    }
