"""Metadata catalog for full-site search and global feature overview (v2).

Automatically inspects:
- `_conf_schema.json` visible leaf keys
- `astrbot_host/native_extensions/*/settings-schema.json`
- `companion_v2/system_prompts/catalog.py` (all built-in system prompt slots)
- `companion_v2` canonical `FieldRegistry` domain fields
- `astrbot_host/integration_catalog.py` (`BUNDLED_EXTENSIONS` + `EXTERNAL_PROVIDERS`)
- built-in Agent Skills under `skills/*/SKILL.md`
- registered model tasks & performance tuning catalog

so global search never drifts out of sync with backend schemas.
"""

from __future__ import annotations

from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any


PLUGIN_ROOT = Path(__file__).resolve().parents[1]
CONF_SCHEMA_PATH = PLUGIN_ROOT / "_conf_schema.json"
NATIVE_EXTENSIONS_ROOT = PLUGIN_ROOT / "astrbot_host" / "native_extensions"
SKILLS_ROOT = PLUGIN_ROOT / "skills"

NATIVE_EXTENSION_META: dict[str, dict[str, str]] = {
    "game": {
        "name": "游戏棋桌",
        "description": "管理聊天内游戏、网页房间与棋类引擎。",
    },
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
        out.append({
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
        })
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


# Extra beginner-friendly Chinese aliases per built-in system prompt slot.
SYSTEM_PROMPT_EXTRA_ALIASES: dict[str, tuple[str, ...]] = {
    "voice_rules": ("语音标签", "pc_tts", "朗读标签规则", "语音格式规则"),
    "voice_drama": ("Drama 3", "FishAudio Drama 3", "表演指令", "方括号语气指令"),
    "voice_s3_pro": ("S3 Pro", "Fish Audio S3 Pro", "S3 Pro 朗读指令", "局部语气标签", "日语语种标记"),
    "voice_indextts": ("IndexTTS2", "IndexTTS", "情绪指令", "情绪描述"),
    "voice_breeze": ("Breeze", "Breeze TTS", "非语言标签", "pc_instr", "表演说明"),
    "background": ("背景总则", "身份边界", "防越权", "背景资料规则"),
    "relationship": ("相处资料规则", "私聊关系说明"),
    "knowledge": ("世界知识规则", "世界观说明"),
    "memory": ("私聊记忆规则", "记忆摘要说明"),
    "reply_style": ("去AI味", "自然表达", "聊天风格", "防敷衍", "防重复", "不写小作文", "对话风格提示词"),
    "reply_time_style": ("时间表达", "隔夜接话", "问候时间规则"),
    "reply_policy": ("核心回复策略", "感知与媒体边界", "表情包理解规则", "状态归属规则"),
    "reply_cycle": ("聊天中的周期阶段表达", "私聊周期提示词", "周期表达建议"),
    "contact_compose": ("单阶段主动联系提示词", "主动开场提示词"),
    "contact_continuity": ("话题承接提示词", "防重复话题"),
    "contact_plan": ("双阶段规划提示词", "主动规划提示词"),
    "contact_write": ("双阶段写作提示词", "主动写作提示词"),
    "contact_image": ("主动消息配图", "主动生图配图规则", "主动发图提示词"),
    "contact_greeting": ("日常问候提示词", "早安晚安提示词"),
    "contact_night_greeting": ("夜间问候提示词", "晚安问候提示词"),
    "proactive_judge": ("主动发送前自检", "去套话", "主动复核提示词", "人格自检"),
    "state_maintenance": ("状态维护总说明", "后台状态维护提示词"),
    "state_expression": ("状态表达偏好说明", "精力饥饿表达"),
    "state_cycle": ("周期阶段表达", "生理期提示词"),
    "state_mood": ("心情描述提示词", "情绪表达提示词"),
    "journal_common": ("日记与梦境共用说明", "手账写作共用提示词"),
    "journal_diary": ("日记写作提示词", "写日记提示词"),
    "journal_dream": ("梦境写作提示词", "写梦境提示词"),
    "journal_derivatives": ("日记与梦境摘要提示词", "手账摘要提示词"),
}


def system_prompts_catalog() -> list[dict[str, Any]]:
    """Export all built-in system prompt slots directly from catalog.ENTRIES."""
    from companion_v2.system_prompts.catalog import ENTRIES

    items: list[dict[str, Any]] = []
    for entry in ENTRIES:
        aliases = [
            entry.key,
            entry.label,
            entry.group,
            f"{entry.label}提示词",
            "系统提示词",
            *SYSTEM_PROMPT_EXTRA_ALIASES.get(entry.key, ()),
        ]
        if entry.can_disable:
            aliases.extend(("关闭可选提示词", f"关闭{entry.label}"))
        items.append({
            "key": entry.key,
            "label": entry.label,
            "group": entry.group,
            "description": entry.description,
            "can_disable": bool(entry.can_disable),
            "aliases": list(dict.fromkeys(a for a in aliases if a)),
        })
    return items


@lru_cache(maxsize=1)
def _static_field_registry_summary() -> dict[str, Any]:
    """Assemble the canonical domain FieldRegistry field metadata without live DB/AstrBot."""
    from companion_v2.conversation.busy_gate import configuration_fields as busy_fields
    from companion_v2.conversation.content.authoring_service import (
        configuration_fields as content_authoring_fields,
    )
    from companion_v2.conversation.content.cover_assets import (
        configuration_fields as content_cover_fields,
    )
    from companion_v2.conversation.media.output_settings import (
        configuration_fields as image_output_fields,
    )
    from companion_v2.conversation.media.quota import configuration_fields as image_quota_fields
    from companion_v2.conversation.media.review import configuration_fields as image_review_fields
    from companion_v2.conversation.participation import (
        configuration_fields as participation_fields,
    )
    from companion_v2.conversation.perception_settings import (
        configuration_fields as perception_fields,
    )
    from companion_v2.conversation.recall_settings import configuration_fields as recall_fields
    from companion_v2.conversation.relay_settings import configuration_fields as relay_fields
    from companion_v2.conversation.reply_settings import configuration_fields as reply_fields
    from companion_v2.conversation.segmentation import SegmentationPolicy
    from companion_v2.conversation.voice_reply import VoiceReplyPolicy
    from companion_v2.conversation.web_understanding import configuration_fields as web_fields
    from companion_v2.device.configuration import configuration_fields as phone_fields
    from companion_v2.expression.configuration import (
        configuration_fields as expression_fields,
        group_configuration_fields as expression_group_fields,
        private_configuration_fields as expression_private_fields,
    )
    from companion_v2.expression.reaction_configuration import (
        configuration_fields as reaction_fields,
    )
    from companion_v2.knowledge.configuration import configuration_fields as knowledge_fields
    from companion_v2.library.configuration import configuration_fields as library_fields
    from companion_v2.memory.configuration import configuration_fields as memory_fields
    from companion_v2.memory.episode_settings import configuration_fields as episode_fields
    from companion_v2.memory.person.configuration import (
        configuration_fields as person_fields,
        learning_configuration_fields as person_learning_fields,
    )
    from companion_v2.model_gateway.budget import configuration_fields as budget_fields
    from companion_v2.proactive.configuration import configuration_fields as proactive_fields
    from companion_v2.qzone.configuration import configuration_fields as qzone_fields
    from companion_v2.references.configuration import configuration_fields as reference_fields
    from companion_v2.references.wardrobe import configuration_fields as wardrobe_fields
    from companion_v2.relationships.private_access import (
        configuration_fields as private_access_fields,
    )
    from companion_v2.relationships.profile import (
        configuration_fields as relationship_profile_fields,
    )
    from companion_v2.role_profile.configuration import (
        configuration_fields as role_profile_fields,
    )
    from companion_v2.role_work.growth.configuration import (
        configuration_fields as growth_fields,
        skill_configuration_fields as growth_skill_fields,
    )
    from companion_v2.role_work.life.configuration import configuration_fields as life_fields
    from companion_v2.role_work.state.configuration import configuration_fields as state_fields
    from companion_v2.screen.configuration import configuration_fields as screen_fields
    from companion_v2.system_prompts.configuration import (
        configuration_fields as system_prompt_fields,
    )

    batches = (
        life_fields(),
        growth_fields(),
        growth_skill_fields(),
        role_profile_fields(),
        relationship_profile_fields(),
        state_fields(),
        reply_fields(SegmentationPolicy(), False, 0.8, VoiceReplyPolicy()),
        perception_fields(),
        memory_fields(),
        episode_fields(),
        person_fields(),
        person_learning_fields(),
        image_quota_fields(),
        image_review_fields(),
        image_output_fields(),
        expression_fields(),
        expression_private_fields(),
        expression_group_fields(),
        reaction_fields(),
        busy_fields(),
        participation_fields(),
        knowledge_fields(),
        budget_fields(),
        screen_fields(),
        recall_fields(),
        web_fields(),
        library_fields(),
        reference_fields(),
        wardrobe_fields(),
        qzone_fields(),
        phone_fields(),
        private_access_fields(),
        relay_fields(),
        system_prompt_fields(),
        proactive_fields(),
        content_authoring_fields(),
        content_cover_fields(),
    )
    seen: dict[str, dict[str, Any]] = {}
    group_counts: dict[str, int] = {}
    for batch in batches:
        for fd in batch:
            fid = str(getattr(fd, "field_id", "") or "")
            if not fid or fid in seen:
                continue
            gid = str(getattr(fd, "group_id", "") or "")
            kind_obj = getattr(fd, "kind", None)
            kind = kind_obj.value if hasattr(kind_obj, "value") else str(kind_obj or "text")
            layers = [
                layer.value if hasattr(layer, "value") else str(layer)
                for layer in (getattr(fd, "layers", ()) or ())
            ]
            apply_obj = getattr(fd, "apply_mode", None)
            apply_mode = apply_obj.value if hasattr(apply_obj, "value") else str(apply_obj or "")
            seen[fid] = {
                "field_id": fid,
                "group_id": gid,
                "kind": kind,
                "layers": layers,
                "apply_mode": apply_mode,
                "core_only": bool(getattr(fd, "core_only", False)),
            }
            group_counts[gid] = group_counts.get(gid, 0) + 1

    groups = [
        {"group_id": gid, "field_count": group_counts[gid]}
        for gid in sorted(group_counts)
    ]
    return {
        "group_count": len(groups),
        "field_count": len(seen),
        "groups": groups,
        "fields": [seen[k] for k in sorted(seen)],
    }


def field_registry_catalog(controller: Any = None) -> dict[str, Any]:
    """Export FieldRegistry metadata (live registry merged with static canonical catalog)."""
    summary = _static_field_registry_summary()
    fields_by_id = {item["field_id"]: dict(item) for item in summary["fields"]}
    session = None
    if controller is not None:
        session = getattr(controller, "session", None) or getattr(controller, "last_session", None)
    live_reg = getattr(getattr(getattr(session, "application", None), "configuration", None), "registry", None)
    live_fields = getattr(live_reg, "fields", None)
    if isinstance(live_fields, dict) or hasattr(live_fields, "items"):
        for fid, fd in live_fields.items():
            if not isinstance(fid, str) or not fid or fid in fields_by_id:
                continue
            gid = str(getattr(fd, "group_id", "") or "")
            kind_obj = getattr(fd, "kind", None)
            kind = kind_obj.value if hasattr(kind_obj, "value") else str(kind_obj or "text")
            layers = [
                layer.value if hasattr(layer, "value") else str(layer)
                for layer in (getattr(fd, "layers", ()) or ())
            ]
            apply_obj = getattr(fd, "apply_mode", None)
            apply_mode = apply_obj.value if hasattr(apply_obj, "value") else str(apply_obj or "")
            fields_by_id[fid] = {
                "field_id": fid,
                "group_id": gid,
                "kind": kind,
                "layers": layers,
                "apply_mode": apply_mode,
                "core_only": bool(getattr(fd, "core_only", False)),
            }
    group_counts: dict[str, int] = {}
    for item in fields_by_id.values():
        gid = item["group_id"]
        group_counts[gid] = group_counts.get(gid, 0) + 1
    groups = [{"group_id": gid, "field_count": group_counts[gid]} for gid in sorted(group_counts)]
    return {
        "group_count": len(groups),
        "field_count": len(fields_by_id),
        "groups": groups,
        "fields": [fields_by_id[k] for k in sorted(fields_by_id)],
    }


ECOSYSTEM_PROVIDER_ALIASES: dict[str, tuple[str, ...]] = {
    "game": ("游戏棋桌", "共同游玩", "五子棋", "象棋", "海龟汤", "game_companion"),
    "live": ("直播与表演", "Live2D", "VTube Studio", "OBS", "SoulLink", "弹幕"),
    "reality": ("现实触及", "米家", "摄像头", "手机闹钟", "现实设备台"),
    "together": ("一起房间", "共处电话", "一起看", "一起读", "共读"),
    "image": ("生图与相册", "画面工作室", "参考图库", "NAI 生图"),
    "content": ("创作书架", "作品库", "QQ 空间", "原稿", "写小说"),
    "screen": ("屏幕陪伴", "屏幕台", "主动识屏", "截屏"),
    "video_vision": ("基米看得见视频", "观影机", "外部视频扩展"),
    "private_core_legacy": ("旧版陪伴核心", "旧版插件状态"),
    "bilibot": ("B站联动", "B站 AI Bot", "小电视", "bilibili_ai_bot", "B站动态"),
    "memory_companion": ("长期记忆搭档", "我会牢牢记住你", "记忆面板", "LivingMemory 兼容"),
}


def external_providers_catalog(controller: Any = None) -> list[dict[str, Any]]:
    """Export bundled extensions, EXTERNAL_PROVIDERS, and ecosystem connector entries."""
    from .integration_catalog import BUNDLED_EXTENSIONS, EXTERNAL_PROVIDERS

    entries: list[dict[str, Any]] = []
    seen_caps: set[str] = set()

    for ext in BUNDLED_EXTENSIONS:
        cap = str(ext.get("capability_id") or ext.get("extension_id") or "")
        if not cap or cap in seen_caps:
            continue
        seen_caps.add(cap)
        furniture = ext.get("furniture") if isinstance(ext.get("furniture"), dict) else {}
        aliases = [
            cap,
            str(ext.get("extension_id") or ""),
            str(ext.get("label") or ""),
            str(furniture.get("name") or ""),
            *ECOSYSTEM_PROVIDER_ALIASES.get(cap, ()),
        ]
        entries.append({
            "kind": "bundled_extension",
            "id": str(ext.get("extension_id") or cap),
            "capability_id": cap,
            "label": str(ext.get("label") or cap),
            "description": str(ext.get("description") or ""),
            "furniture_name": str(furniture.get("name") or ""),
            "aliases": list(dict.fromkeys(a for a in aliases if a)),
        })

    for prov in EXTERNAL_PROVIDERS:
        cap = str(prov.get("capability_id") or prov.get("plugin_id") or "")
        if not cap or cap in seen_caps:
            continue
        seen_caps.add(cap)
        furniture = prov.get("furniture") if isinstance(prov.get("furniture"), dict) else {}
        aliases = [
            cap,
            str(prov.get("plugin_id") or ""),
            str(prov.get("label") or ""),
            str(furniture.get("name") or ""),
            *ECOSYSTEM_PROVIDER_ALIASES.get(cap, ()),
        ]
        entries.append({
            "kind": "external_provider",
            "id": str(prov.get("plugin_id") or cap),
            "capability_id": cap,
            "label": str(prov.get("label") or cap),
            "description": str(prov.get("description") or ""),
            "furniture_name": str(furniture.get("name") or ""),
            "aliases": list(dict.fromkeys(a for a in aliases if a)),
        })

    # Include any runtime-registered dynamic providers (e.g. bilibili_ai_bot)
    # plus canonical ecosystem discovery anchors so users can always find ecosystem connectors.
    runtime_providers = []
    manifest = getattr(controller, "integration_manifest", None) if controller is not None else None
    if callable(manifest):
        try:
            payload = manifest()
            if isinstance(payload, dict) and isinstance(payload.get("providers"), list):
                runtime_providers = payload["providers"]
        except Exception:
            runtime_providers = []
    for prov in runtime_providers:
        if not isinstance(prov, dict):
            continue
        cap = str(prov.get("capability_id") or prov.get("plugin_id") or "")
        if not cap or cap in seen_caps:
            continue
        seen_caps.add(cap)
        entries.append({
            "kind": "external_provider",
            "id": str(prov.get("plugin_id") or cap),
            "capability_id": cap,
            "label": str(prov.get("label") or cap),
            "description": str(prov.get("description") or ""),
            "furniture_name": str((prov.get("furniture") or {}).get("name") or ""),
            "aliases": list(dict.fromkeys(
                a for a in (cap, str(prov.get("plugin_id") or ""), str(prov.get("label") or ""),
                            *ECOSYSTEM_PROVIDER_ALIASES.get(cap, ())) if a
            )),
        })

    ecosystem_defaults = (
        ("bilibot", "astrbot_plugin_bilibili_ai_bot", "B站联动（B站 AI Bot / 小电视）",
         "查看 B 站 AI Bot 联动、作息心情同步与动态协同入口。", "小电视"),
        ("memory_companion", "astrbot_plugin_memory_companion", "长期记忆搭档（我会牢牢记住你）",
         "查看独立长期记忆插件联动、记忆协同与 LivingMemory 迁移兼容说明。", "记忆搭档"),
    )
    for cap, plugin_id, label, desc, furniture_name in ecosystem_defaults:
        if cap in seen_caps:
            continue
        seen_caps.add(cap)
        entries.append({
            "kind": "ecosystem_partner",
            "id": plugin_id,
            "capability_id": cap,
            "label": label,
            "description": desc,
            "furniture_name": furniture_name,
            "aliases": list(dict.fromkeys(
                a for a in (cap, plugin_id, label, furniture_name, *ECOSYSTEM_PROVIDER_ALIASES.get(cap, ())) if a
            )),
        })

    return entries


def build_search_catalog(controller: Any = None) -> dict[str, Any]:
    """Build full searchable metadata payload (v2) without exposing secrets."""
    config = getattr(controller, "config", None) if controller is not None else None
    plugin_items = plugin_schema_visible_items()
    for item in plugin_items:
        # Expose live value ONLY for safe boolean toggles; never leak secrets/tokens/keys.
        if item.get("type") == "bool":
            item["current_value"] = _read_config_bool(config, item["path"], item.get("default"))
    extensions = native_extension_schema_catalog()
    tasks = registered_model_tasks(controller)
    return {
        "version": 2,
        "model_tasks": tasks,
        "plugin_config": plugin_items,
        "native_extensions": extensions,
        "performance_tuning": performance_tuning_catalog(),
        "builtin_skills": builtin_skills_catalog(),
        "system_prompts": system_prompts_catalog(),
        "field_registry": field_registry_catalog(controller),
        "external_providers": external_providers_catalog(controller),
    }
