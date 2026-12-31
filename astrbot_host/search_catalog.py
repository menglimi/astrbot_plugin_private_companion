"""Metadata catalog for full-site search and global feature overview.

Automatically inspects `_conf_schema.json`, native extension schemas under
`astrbot_host/native_extensions/*/settings-schema.json`, and registered model
tasks so global search never drifts out of sync with backend schemas.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
from pathlib import Path
import re
from typing import Any, Literal

from companion_v2.system_prompts.catalog import ENTRIES as SYSTEM_PROMPT_ENTRIES


@dataclass(frozen=True)
class RouteSpec:
    """Declarative in-cottage navigation & DOM anchor contract for one config key."""

    tab: str
    next: str = "manage"
    subtab: str = ""
    models_tab: str = ""
    models_sub: str = ""
    decision_view: str = ""
    expression_module: str = ""
    understanding_tab: str = ""
    output_tab: str = ""
    root: str = ""
    target_field: str = ""
    selector: str = ""
    collapsible_id: str = ""

    def to_location(self, *, host_hint: str = "") -> dict[str, Any]:
        loc: dict[str, Any] = {"next": self.next, "tab": self.tab}
        if self.subtab:
            loc["subtab"] = self.subtab
        if self.models_tab:
            loc["modelsTab"] = self.models_tab
        if self.models_sub:
            loc["modelsSub"] = self.models_sub
        if self.decision_view:
            loc["decisionView"] = self.decision_view
        if self.expression_module:
            loc["expressionModule"] = self.expression_module
        if self.understanding_tab:
            loc["understandingTab"] = self.understanding_tab
        if self.output_tab:
            loc["outputTab"] = self.output_tab
        if self.root:
            loc["root"] = self.root
        if self.target_field:
            loc["targetField"] = self.target_field
        if self.selector:
            loc["selector"] = self.selector
        if self.collapsible_id:
            loc["collapsibleId"] = self.collapsible_id
        if host_hint:
            loc["hostConfigHint"] = host_hint
        return loc


@dataclass(frozen=True)
class ConfigSearchMeta:
    """Single-Source-of-Truth search metadata for a schema/backend config key."""

    canonical_key: str
    zh_label: str = ""
    zh_help: str = ""
    aliases: tuple[str, ...] = ()
    ui_surface: Literal["cottage_control", "host_config_only", "internal_hidden"] = "host_config_only"
    route: RouteSpec | None = None
    host_hint_override: str = ""
    deprecated: bool = False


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
    "first_person_thinking_monologue": ("第一人称思考", "内心独白", "第一人称心流", "思考过程", "去审题感"),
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
    "model.conversation_temperature": (
        "对话温度", "回复温度", "模型温度", "temperature", "conversation_temperature", "随机度",
    ),
    "model.background_temperature_locked": (
        "后台任务温度锁 0", "后台温度锁0", "后台锁温", "结构化任务温度", "temperature=0", "background_temperature_locked",
    ),
    "model.background_reasoning_policy": (
        "思考强度", "后台思考", "后台任务思考强度", "后台思考强度", "推理强度",
        "reasoning", "reasoning_policy", "background_reasoning_policy",
        "跟随模型提供商", "智能省流", "低思考省流", "关闭思考",
    ),
    "model.background_thinking_max_output_tokens": (
        "思考模型输出上限", "后台思考输出上限", "输出上限覆盖", "思考截断", "空回复",
        "thinking_output_cap", "background_thinking_max_output_tokens", "max_output_tokens",
    ),
    "model.thinking_empty_reply_continuation_enabled": (
        "推理模型纯思考空回复原地自愈", "纯思考空回复", "思考空回复", "纯思考自愈", "原地续写",
        "reasoning_content", "DeepSeek-R1", "Gemini Thinking", "Claude Thinking",
        "thinking_empty_reply_continuation_enabled",
    ),
    "model.background_streaming_policy": (
        "后台流式", "后台任务流式", "关闭流式", "后台非流式", "后台流式传输", "后台任务流式传输策略",
        "streaming_policy", "background_streaming_policy", "流式保活", "非流式",
        "后台缓存", "KV缓存", "结构化非流式",
    ),
    "runtime.group_talk_value": (
        "群聊自然活跃度", "看群活跃度", "群聊话痨度", "自然看群", "talk_value",
        "group_talk_value", "自然概率看群", "轮数还债",
    ),
    "runtime.group_auto_quote_policy": (
        "群聊自动引用策略", "自动引用", "概率引用", "按楼层距离引用", "距离引用",
        "probabilistic", "group_auto_quote_policy",
    ),
    "runtime.group_peer_bot_ids": (
        "同群其他机器人账号列表", "其他机器人", "防互刷", "防死循环", "peer_bot",
        "group_peer_bot_ids",
    ),
    "runtime.tool_result_compaction_preset": (
        "工具结果折叠预设", "保守无损", "conservative_lossless", "无损折叠",
        "工具结果折叠", "工具折叠档位", "tool_result_compaction_preset",
    ),
    "runtime.tool_result_compaction_enabled": (
        "工具结果折叠", "超长工具结果折叠", "折叠工具输出", "tool_result_compaction_enabled",
    ),
    "runtime.tool_result_compaction_min_chars": (
        "工具结果折叠阈值", "工具折叠字符阈值", "tool_result_compaction_min_chars",
    ),
    "runtime.tool_result_compaction_max_chars": (
        "工具结果折叠上限", "工具折叠最大字符", "tool_result_compaction_max_chars",
    ),
    "runtime.kv_history_compaction_enabled": (
        "历史阶梯压缩", "热缓存异步对话压缩总开关", "已完成历史轮次压缩", "KV缓存安全压缩", "kv_history_compaction_enabled",
    ),
    "runtime.kv_history_compaction_private_enabled": (
        "私聊热缓存异步对话压缩", "私聊热缓存压缩", "私聊对话压缩", "私聊长对话压缩", "kv_history_compaction_private_enabled",
    ),
    "runtime.kv_history_compaction_group_enabled": (
        "群聊热缓存异步对话压缩", "群聊热缓存压缩", "群聊对话压缩", "群聊长对话压缩", "kv_history_compaction_group_enabled",
    ),
    "runtime.kv_history_compaction_mode": (
        "对话压缩摘要方式", "热缓存语义摘要", "快速截断压缩", "warm_llm", "extractive", "kv_history_compaction_mode",
    ),
    "runtime.kv_history_compaction_trigger_ratio": (
        "按模型上限自动触发比例", "热缓存压缩触发比例", "对话压缩触发比例", "75%", "kv_history_compaction_trigger_ratio",
    ),
    "runtime.kv_history_compaction_provider_id": (
        "对话压缩摘要独立模型", "热缓存压缩模型", "压缩独立模型ID", "kv_history_compaction_provider_id",
    ),
    "runtime.kv_history_compaction_timeout_seconds": (
        "后台异步压缩超时上限", "热缓存压缩超时", "kv_history_compaction_timeout_seconds",
    ),
    "runtime.kv_history_compaction_private_max_messages": (
        "私聊对话压缩手动消息上限", "私聊手动消息上限", "kv_history_compaction_private_max_messages",
    ),
    "runtime.kv_history_compaction_private_max_chars": (
        "私聊对话压缩手动字符上限", "私聊手动字符上限", "kv_history_compaction_private_max_chars",
    ),
    "runtime.kv_history_compaction_group_max_messages": (
        "群聊对话压缩手动消息上限", "群聊手动消息上限", "kv_history_compaction_group_max_messages",
    ),
    "runtime.kv_history_compaction_group_max_chars": (
        "群聊对话压缩手动字符上限", "群聊手动字符上限", "kv_history_compaction_group_max_chars",
    ),
    "runtime.kv_history_compaction_max_messages": (
        "历史压缩消息上限", "阶梯压缩消息数", "kv_history_compaction_max_messages",
    ),
    "runtime.kv_history_compaction_max_chars": (
        "历史压缩字符上限", "阶梯压缩字符数", "kv_history_compaction_max_chars",
    ),
    "runtime.kv_history_compaction_step_ratio": (
        "历史压缩保留比例", "阶梯压缩保留比例", "kv_history_compaction_step_ratio",
    ),
    "runtime.post_reply_sticker_enabled": (
        "回复后表情", "回复后表情补片", "群聊回复后表情", "零额外轮次表情", "顺手配表情",
        "post_reply_sticker_enabled", "表情补片",
    ),
    "runtime.post_reply_sticker_min_score": (
        "回复后表情契合度", "顺手配表情最低契合度", "post_reply_sticker_min_score",
    ),
    "runtime.post_reply_sticker_probability": (
        "回复后表情概率", "顺手配表情触发概率", "post_reply_sticker_probability",
    ),
    "runtime.post_reply_sticker_placement_mode": (
        "回复后表情插入位置", "表情混排", "自然混排", "natural_mixed", "after_text",
        "post_reply_sticker_placement_mode",
    ),
    "runtime.post_reply_sticker_inline_after_text": (
        "独立延迟表情包", "纯图气泡", "表情延迟发", "2-5.5秒纯图", "同气泡发表情",
        "post_reply_sticker_inline_after_text", "runtime.post_reply_sticker_inline_after_text",
    ),
    "runtime.group_zone_c_temporal_elision_enabled": (
        "轻量时间线", "时间线省略", "去冗余时间戳", "Zone-C", "group_zone_c_temporal_elision_enabled",
    ),
    "runtime.group_laya_peer_framing_enabled": (
        "群友视角", "同辈视角", "Laya同辈视角", "去审题感", "group_laya_peer_framing_enabled",
    ),
    "runtime.group_voluntary_silence_enabled": (
        "自主静默", "群聊不强行接话", "自然静默", "group_voluntary_silence_enabled",
    ),
    "runtime.group_post_gen_freshness_gate_enabled": (
        "新鲜度复核", "时效复核", "生成后复核", "防过时回复", "group_post_gen_freshness_gate_enabled",
    ),
    "runtime.passive_cadence_opener_diversity_enabled": (
        "开场去重", "防固定开头", "开场句式多样性", "passive_cadence_opener_diversity_enabled",
    ),
    "self_profile.proactive_enabled": (
        "主动换资料", "主动改资料", "自主更新QQ资料", "self_profile_proactive_enabled", "self_profile.proactive_enabled",
    ),
    "self_profile.allow_avatar": (
        "主动换头像", "QQ头像", "更换QQ头像", "self_profile_allow_avatar", "self_profile.allow_avatar",
    ),
    "self_profile.allow_signature": (
        "改个性签名", "修改QQ签名", "主动改签名", "self_profile_allow_signature", "self_profile.allow_signature",
    ),
    "self_profile.allow_nickname": (
        "改QQ昵称", "修改昵称", "主动改昵称", "self_profile_allow_nickname", "self_profile.allow_nickname",
    ),
    "self_profile.allow_group_card": (
        "改群名片", "修改群名片", "主动改群名片", "self_profile_allow_group_card", "self_profile.allow_group_card",
    ),
    "storage.sqlite_low_io": (
        "低IO", "4C4G", "关闭mmap", "SQLite低IO", "sqlite_low_io", "storage.sqlite_low_io",
    ),
    "runtime.post_reply_sticker_context_borrow_enabled": (
        "顺手偷图", "表情包上下文借用", "借用群聊表情包", "偷图",
        "post_reply_sticker_context_borrow_enabled",
    ),
    "runtime.post_reply_sticker_aesthetic_gate_enabled": (
        "借用画风把关", "表情美学门禁", "偷图美学门禁", "画风美学门禁", "借用表情过滤", "防违和梗图",
        "post_reply_sticker_aesthetic_gate_enabled",
    ),
    "runtime.post_reply_sticker_aesthetic_min_alignment": (
        "美学契合下限", "借用表情画风契合度", "画风契合下限", "借用表情契合阈值",
        "post_reply_sticker_aesthetic_min_alignment",
    ),
    "trim_historical_reasoning": (
        "思考裁剪", "裁剪历史思考", "历史未签名思考裁剪", "省Token思考裁剪", "trim_historical_reasoning",
    ),
    "keep_recent_reasoning_turns": (
        "保留最近思考轮数", "保留历史思考", "保留近期思考", "思考裁剪保留轮数", "keep_recent_reasoning_turns",
    ),
    "segmentation.strip_trailing_bubble_comma": (
        "气泡去尾逗号", "去尾逗号", "气泡断句去逗号", "strip_trailing_bubble_comma",
    ),
    "segmentation.allow_short_lead_bubble": (
        "短首泡", "短反应起手", "2-4字起手", "首条短气泡", "allow_short_lead_bubble",
    ),
    "segmentation.strip_trailing_bubble_period": (
        "去尾句号", "气泡句号", "剥离句号", "strip_trailing_bubble_period",
    ),
    "runtime.tool_result_epoch_min_chars": (
        "工具检查点字符阈值", "KV批量冻结", "tool_result_epoch_min_chars",
    ),
    "runtime.tool_result_epoch_min_items": (
        "工具检查点条数阈值", "KV批量冻结条数", "tool_result_epoch_min_items",
    ),
    "media.group_vision_thinking_effort": (
        "群图预看图思考", "看图思考档位", "后台识图思考", "group_vision_thinking_effort",
    ),
    "poke.super_poke_trigger_mode": (
        "五连戳语义触发", "五连戳触发方式", "彩蛋触发模式", "laya_semantic", "super_poke_trigger_mode",
    ),
    "poke.tool_max_times": (
        "主动连戳上限", "主动戳一戳次数上限", "主动连戳", "tool_max_times",
    ),
    "poke.tool_rate_limit_per_min": (
        "主动戳一戳限频", "主动连戳频率上限", "tool_rate_limit_per_min",
    ),
    "poke.poke_pacing_min_ms": (
        "连戳最小节拍", "戳一戳节拍间隔", "poke_pacing_min_ms",
    ),
    "poke.poke_pacing_max_ms": (
        "连戳最大节拍", "戳一戳节拍间隔", "poke_pacing_max_ms",
    ),
    "runtime.group_tool_discovery_enabled": (
        "按需加载工具", "延迟工具发现", "延迟工具检索", "群聊延迟工具", "KV 缓存安全工具",
        "companion_tool_search", "group_tool_discovery_enabled",
    ),
    "runtime.group_banter_fast_path_enabled": (
        "群聊轻快纯聊通道", "轻快纯聊", "纯聊通道", "群聊纯聊加速", "零工具闲聊通道", "群聊快速闲聊",
        "group_banter_fast_path_enabled",
    ),
    "runtime.group_banter_fast_path_provider_id": (
        "群聊轻快纯聊独立模型", "纯聊独立快模型", "轻快纯聊模型", "纯聊模型ID",
        "group_banter_fast_path_provider_id",
    ),
    "runtime.group_banter_fast_path_thinking_mode": (
        "群聊轻快纯聊思考档位", "纯聊思考档位", "纯聊低思考", "轻快纯聊推理强度",
        "group_banter_fast_path_thinking_mode",
    ),
    "runtime.group_banter_fast_path_max_turns": (
        "群聊轻快纯聊保留轮数", "纯聊保留轮数", "纯聊历史窗口", "轻快纯聊轮数",
        "group_banter_fast_path_max_turns",
    ),
    "runtime.pre_first_token_steering_enabled": (
        "首字发出前实时补话打断", "实时打断", "思考中补话", "steering", "中途改口",
        "首字前打断", "补话合并", "pre_first_token_steering_enabled",
        "conversation.runtime.pre_first_token_steering_enabled",
    ),
    "runtime.async_subagent_research_enabled": (
        "重检索异步后台协查", "后台查资料", "异步子代理", "subagent", "群聊卡顿", "不堵队列", "后台协查",
        "async_subagent_research_enabled", "conversation.runtime.async_subagent_research_enabled",
    ),
    "runtime.async_subagent_max_concurrent": (
        "后台协查每角色并发上限", "后台协查并发上限", "异步子代理并发", "subagent并发", "重检索并发上限",
        "async_subagent_max_concurrent", "conversation.runtime.async_subagent_max_concurrent",
    ),
    "runtime.async_subagent_timeout_seconds": (
        "异步后台协查总超时", "异步后台协查总超时（秒）", "后台协查总超时", "后台协查超时",
        "异步子代理超时", "subagent超时",
        "async_subagent_timeout_seconds", "conversation.runtime.async_subagent_timeout_seconds",
    ),
    "runtime.async_subagent_max_steps": (
        "异步后台协查最大步数", "后台协查最大步数", "后台协查步数",
        "异步子代理步数", "subagent步数",
        "async_subagent_max_steps", "conversation.runtime.async_subagent_max_steps",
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
    "media.layered_image_decay_enabled": (
        "多图分层清晰度衰减与图文互斥", "多图压缩", "图片压缩", "多图清晰度", "视觉压缩",
        "多图分层衰减", "多图清晰度衰减", "视觉预算",
        "图文互斥", "延迟懒编码", "640px", "128px", "layered_image_decay_enabled",
    ),
    "media.layered_image_active_max_edge": (
        "近期活跃图片高清最长边", "活跃图片分辨率", "高清图片最长边", "看图清晰度",
        "640px", "1024px", "layered_image_active_max_edge",
    ),
}

# Declarative SSOT routes & semantic hints for `_conf_schema.json` leaves so
# search-engine.js consumes one authoritative definition without wrong-domain toasts.
PLUGIN_CONFIG_META: dict[str, ConfigSearchMeta] = {
    "model.conversation_temperature": ConfigSearchMeta(
        canonical_key="model.conversation_temperature",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="models", models_tab="fn", models_sub="cfg", root="#modelWorkspace",
            target_field="conversation_temperature",
            selector='[data-global-default-field="conversation_temperature"], .model-temp-card',
        ),
    ),
    "model.background_temperature_locked": ConfigSearchMeta(
        canonical_key="model.background_temperature_locked",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="models", models_tab="fn", models_sub="cfg", root="#modelWorkspace",
            target_field="background_temperature_locked",
            selector='[data-global-default-field="background_temperature_locked"], .model-temp-card',
        ),
    ),
    "model.background_reasoning_policy": ConfigSearchMeta(
        canonical_key="model.background_reasoning_policy",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="models", models_tab="fn", models_sub="cfg", root="#modelWorkspace",
            target_field="background_reasoning_policy",
            selector='[data-reasoning-policy-card], [data-global-default-field="background_reasoning_policy"]',
        ),
    ),
    "model.background_streaming_policy": ConfigSearchMeta(
        canonical_key="model.background_streaming_policy",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="models", models_tab="fn", models_sub="cfg", root="#modelWorkspace",
            target_field="background_streaming_policy",
            selector='[data-global-default-field="background_streaming_policy"], [data-streaming-policy-card]',
        ),
    ),
    "model.thinking_empty_reply_continuation_enabled": ConfigSearchMeta(
        canonical_key="model.thinking_empty_reply_continuation_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="models", models_tab="fn", models_sub="cfg", root="#modelWorkspace",
            target_field="thinking_empty_reply_continuation_enabled",
            selector='#modelRuntimeHostWorkspace [data-wb-field="thinking_empty_reply_continuation_enabled"], #modelResilienceSection, #modelRuntimeHostWorkspace',
        ),
    ),
    "runtime.group_zone_c_temporal_elision_enabled": ConfigSearchMeta(
        canonical_key="conversation.presentation.group_zone_c_temporal_elision_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#decisionReplyWorkspace",
            target_field="group_zone_c_temporal_elision_enabled",
            selector='[data-wb-field="group_zone_c_temporal_elision_enabled"], #decisionReplyWorkspace',
        ),
    ),
    "runtime.group_laya_peer_framing_enabled": ConfigSearchMeta(
        canonical_key="conversation.presentation.group_laya_peer_framing_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", subtab="laya", decision_view="laya", root="#layaControlCenter",
            target_field="group_laya_peer_framing_enabled",
            selector='[data-laya-hub-row="group_laya_peer_framing_enabled"], [data-wb-field="group_laya_peer_framing_enabled"], #layaControlCenter',
        ),
    ),
    "runtime.group_voluntary_silence_enabled": ConfigSearchMeta(
        canonical_key="conversation.presentation.group_voluntary_silence_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", subtab="laya", decision_view="laya", root="#layaControlCenter",
            target_field="group_voluntary_silence_enabled",
            selector='[data-laya-hub-row="group_voluntary_silence_enabled"], [data-wb-field="group_voluntary_silence_enabled"], #layaControlCenter',
        ),
    ),
    "runtime.group_post_gen_freshness_gate_enabled": ConfigSearchMeta(
        canonical_key="conversation.presentation.group_post_gen_freshness_gate_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", subtab="laya", decision_view="laya", root="#layaControlCenter",
            target_field="group_post_gen_freshness_gate_enabled",
            selector='[data-laya-hub-row="group_post_gen_freshness_gate_enabled"], [data-wb-field="group_post_gen_freshness_gate_enabled"], #layaControlCenter',
        ),
    ),
    "runtime.passive_cadence_opener_diversity_enabled": ConfigSearchMeta(
        canonical_key="conversation.presentation.passive_cadence_opener_diversity_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="expression", subtab="segment", expression_module="expression-text", root="#replyWorkspace",
            target_field="passive_cadence_opener_diversity_enabled",
            selector='[data-wb-field="passive_cadence_opener_diversity_enabled"], #replyWorkspace',
        ),
    ),
    "runtime.diary_backfill_max_days": ConfigSearchMeta(
        canonical_key="runtime.diary_backfill_max_days",
        ui_surface="host_config_only",
        route=RouteSpec(
            tab="diary", next="life", root="#lifeConfigWorkspace",
            selector="#lifeConfigWorkspace",
        ),
        host_hint_override="往日日记补写回看天数为插件全局设置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
    ),
    "runtime.qzone_life_publish_diary_lookback_days": ConfigSearchMeta(
        canonical_key="runtime.qzone_life_publish_diary_lookback_days",
        ui_surface="host_config_only",
        route=RouteSpec(
            tab="action", root="#qzoneConfigWorkspace",
            selector="#qzoneConfigWorkspace",
        ),
        host_hint_override="QQ 空间生活说说回看日记天数为插件全局设置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
    ),
    "runtime.tool_result_epoch_min_chars": ConfigSearchMeta(
        canonical_key="runtime.tool_result_epoch_min_chars",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
            target_field="tool_result_epoch_min_chars",
            selector='#groupToolBudgetWorkspace [data-wb-field="tool_result_epoch_min_chars"], #groupToolBudgetWorkspace',
        ),
    ),
    "runtime.tool_result_epoch_min_items": ConfigSearchMeta(
        canonical_key="runtime.tool_result_epoch_min_items",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
            target_field="tool_result_epoch_min_items",
            selector='#groupToolBudgetWorkspace [data-wb-field="tool_result_epoch_min_items"], #groupToolBudgetWorkspace',
        ),
    ),
    "media.group_vision_thinking_effort": ConfigSearchMeta(
        canonical_key="media.group_vision_thinking_effort",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#decisionReplyWorkspace",
            target_field="group_vision_thinking_effort",
            selector='[data-wb-field="group_vision_thinking_effort"], #decisionReplyWorkspace',
        ),
    ),
    "storage.sqlite_low_io": ConfigSearchMeta(
        canonical_key="storage.sqlite_low_io",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="data", subtab="storage", root="#storageWorkspace",
            target_field="sqlite_low_io",
            selector='[data-storage-low-io-toggle], [data-search-key="storage.sqlite_low_io"]',
        ),
    ),
    "runtime.group_talk_value": ConfigSearchMeta(
        canonical_key="runtime.group_talk_value",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#decisionReplyWorkspace",
            target_field="group_talk_value",
            selector='[data-wb-field="group_talk_value"], #decisionReplyWorkspace',
        ),
    ),
    "runtime.group_auto_quote_policy": ConfigSearchMeta(
        canonical_key="runtime.group_auto_quote_policy",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="expression", subtab="components", expression_module="expression-platform",
            root="#replyWorkspace",
            target_field="group_auto_quote_policy",
            selector='[data-wb-field="group_auto_quote_policy"], #replyWorkspace',
        ),
    ),
    "runtime.tool_result_compaction_preset": ConfigSearchMeta(
        canonical_key="runtime.tool_result_compaction_preset",
        ui_surface="host_config_only",
        route=RouteSpec(
            tab="maintenance", subtab="cache", root="#maintenanceWorkspace",
            selector="#maintenanceWorkspace",
        ),
        host_hint_override="「工具结果折叠预设档位（含保守无损）」为插件全局上下文压缩配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
    ),
    "runtime.group_peer_bot_ids": ConfigSearchMeta(
        canonical_key="runtime.group_peer_bot_ids",
        ui_surface="host_config_only",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#decisionReplyWorkspace",
            selector="#decisionReplyWorkspace",
        ),
        host_hint_override="同群其他机器人账号列表为插件全局防互刷配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
    ),
    "runtime.post_reply_sticker_enabled": ConfigSearchMeta(
        canonical_key="runtime.post_reply_sticker_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", subtab="laya", decision_view="laya", root="#layaControlCenter",
            target_field="runtime.post_reply_sticker_enabled",
            selector='[data-search-key="runtime.post_reply_sticker_enabled"], [data-laya-hub-row="runtime.post_reply_sticker_enabled"], #layaControlCenter',
        ),
    ),
    "runtime.group_tool_discovery_enabled": ConfigSearchMeta(
        canonical_key="runtime.group_tool_discovery_enabled",
        ui_surface="host_config_only",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
            selector='#groupToolBudgetWorkspace [data-wb-field="group_tool_discovery_enabled"], #groupToolBudgetWorkspace',
        ),
        host_hint_override="「群聊 KV 缓存安全延迟工具检索」为插件全局工具治理开关，请在 AstrBot 后台「插件配置 → 运行」中修改。",
    ),
    "runtime.pre_first_token_steering_enabled": ConfigSearchMeta(
        canonical_key="conversation.runtime.pre_first_token_steering_enabled",
        ui_surface="cottage_control",
        route=RouteSpec(
            tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
            target_field="pre_first_token_steering_enabled",
            selector='#asyncSubagentWorkspaceSection [data-wb-field="pre_first_token_steering_enabled"], #asyncSubagentWorkspaceSection',
        ),
    ),
}


def resolve_plugin_config_meta(path: str) -> ConfigSearchMeta | None:
    """Resolve declarative SSOT metadata by exact path or semantic prefix."""
    direct = PLUGIN_CONFIG_META.get(path)
    if direct is not None:
        return direct
    if path.startswith("self_profile."):
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="setup", root="#setupGuideHost",
                target_field=path,
                selector='[data-experience-presets-host], #setupGuideHost',
            ),
        )
    if path.startswith("runtime.group_banter_fast_path_"):
        field = path.split(".", 1)[1]
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
                target_field=field,
                selector=f'#groupToolBudgetWorkspace [data-search-key="runtime.{field}"], #groupToolBudgetWorkspace [data-wb-field="{field}"], #groupBanterFastPathSection',
            ),
        )
    if path.startswith("runtime.async_subagent_"):
        field = path.split(".", 1)[1]
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="decision", decision_view="tempo", root="#groupToolBudgetWorkspace",
                target_field=field,
                selector=f'#asyncSubagentWorkspaceSection [data-wb-field="{field}"], #asyncSubagentWorkspaceSection',
            ),
        )
    if path.startswith("runtime.post_reply_sticker_"):
        field = path.split(".", 1)[1]
        is_adv = field in {
            "post_reply_sticker_min_score",
            "post_reply_sticker_probability",
            "post_reply_sticker_aesthetic_min_alignment",
        }
        is_sub = field in {
            "post_reply_sticker_placement_mode",
            "post_reply_sticker_inline_after_text",
            "post_reply_sticker_context_borrow_enabled",
            "post_reply_sticker_aesthetic_gate_enabled",
        }
        selector = (
            f'[data-search-key="runtime.{field}"], [data-laya-adv-field="runtime.{field}"], '
            f'[data-laya-collapsible="advanced_thresholds"], #layaControlCenter'
            if is_adv
            else (
                f'[data-search-key="runtime.{field}"], [data-laya-sub-toggle="runtime.{field}"], '
                f'[data-laya-hub-row="runtime.post_reply_sticker_enabled"], #layaControlCenter'
                if is_sub
                else f'[data-search-key="runtime.{field}"], [data-laya-hub-row="runtime.{field}"], #layaControlCenter'
            )
        )
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="decision", subtab="laya", decision_view="laya", root="#layaControlCenter",
                target_field=path,
                selector=selector,
            ),
        )
    if path.startswith("media.layered_image_"):
        field = path.split(".", 1)[1]
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="understanding", understanding_tab="image",
                root="#contextImageWorkspace",
                target_field=field,
                selector=f'#layeredImageSection [data-wb-field="{field}"], #layeredImageSection, #layeredImageHostWorkspace',
            ),
        )
    if path.startswith("runtime.kv_history_compaction_"):
        field = path.split(".", 1)[1]
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="cottage_control",
            route=RouteSpec(
                tab="maintenance", subtab="cache", root="#kvCompactionWorkspace",
                target_field=field,
                selector=f'#kvCompactionWorkspace [data-search-key="runtime.{field}"], #kvCompactionWorkspace [data-wb-field="{field}"], #kvCompactionWorkspace',
            ),
        )
    if path.startswith("runtime.tool_result_compaction_"):
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="host_config_only",
            route=RouteSpec(
                tab="maintenance", subtab="cache", root="#maintenanceWorkspace",
                selector="#maintenanceWorkspace",
            ),
            host_hint_override="工具结果上下文压缩参数为插件全局配置，请在 AstrBot 后台「插件配置 → 运行」中修改。",
        )
    if path.startswith("voice_reply.voice_drift_") or path.startswith("voice_reply.voice_group_ambient_"):
        return ConfigSearchMeta(
            canonical_key=path,
            ui_surface="host_config_only",
            route=RouteSpec(
                tab="expression", subtab="voice", expression_module="expression-voice",
                root="#voiceReplyPolicyWorkspace",
                selector="#voiceReplyPolicyWorkspace",
            ),
            host_hint_override="群聊语音插楼衔接与自发语音超时护栏为插件全局语音配置，请在 AstrBot 后台「插件配置 → 回复｜语音强化」中修改。",
        )
    return None


def _template_list_aliases(raw: dict[str, Any]) -> list[str]:
    """Harvest visible template names and subfield keys/labels into parent search aliases."""
    aliases: list[str] = []
    seen: set[str] = set()

    def _add(text: Any) -> None:
        if not isinstance(text, str):
            return
        val = text.strip()
        if val and val not in seen:
            seen.add(val)
            aliases.append(val)

    templates = raw.get("templates")
    if not isinstance(templates, dict):
        return aliases
    for template in templates.values():
        if not isinstance(template, dict) or template.get("invisible") is True:
            continue
        _add(template.get("name"))
        items = template.get("items")
        if not isinstance(items, dict):
            continue
        for child_key, child_raw in items.items():
            if not isinstance(child_raw, dict) or child_raw.get("invisible") is True:
                continue
            _add(child_raw.get("description") or child_raw.get("title"))
            _add(child_key)
    return aliases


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
        aliases: list[str] = []
        extra_aliases = PLUGIN_CONFIG_ALIASES.get(path)
        if extra_aliases:
            aliases.extend(extra_aliases)
        raw_options = raw.get("options")
        if isinstance(raw_options, list):
            for opt in raw_options:
                if isinstance(opt, str) and opt.strip() and opt.strip() not in aliases:
                    aliases.append(opt.strip())
        if field_type == "template_list":
            for alias in _template_list_aliases(raw):
                if alias not in aliases:
                    aliases.append(alias)
        meta = resolve_plugin_config_meta(path)
        if meta is not None:
            if meta.aliases:
                for alias in meta.aliases:
                    if alias not in aliases:
                        aliases.append(alias)
            entry["ui_surface"] = meta.ui_surface
            if meta.route is not None:
                entry["location"] = meta.route.to_location(host_hint=meta.host_hint_override)
        if aliases:
            entry["aliases"] = aliases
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
            item_entry: dict[str, Any] = {
                "path": path,
                "group": gid,
                "group_title": gtitle,
                "label": str(raw.get("description") or raw.get("title") or key),
                "hint": str(raw.get("hint") or ""),
                "type": str(field_type or "string"),
            }
            if field_type == "template_list":
                tpl_aliases = _template_list_aliases(raw)
                if tpl_aliases:
                    item_entry["aliases"] = tpl_aliases
            items.append(item_entry)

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
            "key": "lane_isolation_enabled",
            "group": "models.tab",
            "section": "laya",
            "label": "Laya 前后台车道硬隔离",
            "hint": "将实时聊天决策与后台任务隔离到不同并发车道，避免后台批处理阻塞前台响应。",
            "aliases": [
                "前后台车道硬隔离", "车道隔离", "Laya 车道隔离", "前台防阻塞",
                "lane_isolation_enabled", "laya.lane_isolation_enabled", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "foreground_max_concurrency",
            "group": "models.tab",
            "section": "laya",
            "label": "Laya 前台并行决策槽位上限",
            "hint": "前台实时聊天车道允许同时发起的 Laya 决策并发上限（1–32，默认 8）。",
            "aliases": [
                "前台并发上限", "前台并行决策槽位", "Laya 前台并发", "并发槽位",
                "foreground_max_concurrency", "laya.foreground_max_concurrency", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "max_questions_per_request",
            "group": "models.tab",
            "section": "laya",
            "label": "Laya 单次判断问题数上限",
            "hint": "0 = 自动适配；超限时自动并行拆批不丢问题。高容量判断模型（如 Google decision-2）可设 32–256。",
            "aliases": [
                "单次判断问题数上限", "单次问题上限", "最大问题数", "并行拆批", "问题数上限",
                "decision-2", "Jev 422", "max_questions_per_request", "laya.max_questions_per_request",
                "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "max_batch_tokens",
            "group": "models.tab",
            "section": "laya",
            "label": "Laya 单次判断批量总 Token 预算",
            "hint": "0 = 按三档模型自动适配（Gemini Decision 64K / 官方原研 Jev 32K 共享前缀 / 本地与 4B 24K 防 422）；可自定义 0–1000000。",
            "aliases": [
                "单次判断批量总 Token 预算", "批量总Token预算", "批量Token预算", "判断Token预算",
                "Jev 422", "max_batch_tokens", "laya.max_batch_tokens", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "laya.decision_private_context_messages",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 私聊决策历史条数上限",
            "hint": "0 = 自动按三档模型适配（Gemini Decision 16 条 / 官方原研 Jev 12 条 / 本地 4B 6 条）；手动范围 4–40 条。",
            "aliases": [
                "私聊决策历史条数上限", "私聊决策上下文", "决策上下文条数", "私聊上下文轮数",
                "decision_private_context_messages", "laya.decision_private_context_messages",
                "gemini-decision-2", "jev-latest", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "laya.decision_group_context_messages",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 群聊决策历史条数上限",
            "hint": "0 = 自动按三档模型适配（Gemini Decision 28 条 / 官方原研 Jev 24 条 / 本地 4B 18 条）；手动范围 8–60 条。",
            "aliases": [
                "群聊决策历史条数上限", "群聊决策上下文", "群聊上下文条数", "决策上下文条数",
                "decision_group_context_messages", "laya.decision_group_context_messages",
                "gemini-decision-2", "jev-latest", "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "laya.decision_debounce_context_messages",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 私聊防抖补话上下文条数",
            "hint": "0 = 自动（Gemini Decision 4 条 / 官方原研 Jev 4 条 / 本地 4B 2 条）；手动范围 2–12 条。",
            "aliases": [
                "私聊防抖补话上下文条数", "防抖上下文条数", "补话上下文", "细分场景上下文覆盖",
                "decision_debounce_context_messages", "laya.decision_debounce_context_messages",
                "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "laya.decision_proactive_context_messages",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 主动消息预筛上下文条数",
            "hint": "0 = 自动（Gemini Decision 12 条 / 官方原研 Jev 10 条 / 本地 4B 6 条）；手动范围 4–24 条。",
            "aliases": [
                "主动消息预筛上下文条数", "主动预筛上下文", "细分场景上下文覆盖",
                "decision_proactive_context_messages", "laya.decision_proactive_context_messages",
                "laya", "jev", "决策模型",
            ],
        },
        {
            "key": "laya.decision_background_context_messages",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 后台状态与干预上下文条数",
            "hint": "0 = 自动（Gemini Decision 20 条 / 官方原研 Jev 16 条 / 本地 4B 12 条）；手动范围 6–40 条。",
            "aliases": [
                "后台状态与干预上下文条数", "后台上下文条数", "角色干预上下文", "状态预筛上下文", "细分场景上下文覆盖",
                "decision_background_context_messages", "laya.decision_background_context_messages",
                "laya", "jev", "决策模型",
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
        {
            "key": "busy_reply_gate_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "忙碌延迟回复门控（消费 wake_urgency 意图头）（Laya 控制中心）",
            "hint": "开启后在角色忙碌窗口期由 Laya 评估消息紧迫度决定立即回应还是延后回复。",
            "aliases": [
                "忙碌延迟回复门控", "忙碌状态防打扰", "忙碌门控", "wake_urgency",
                "busy_gate", "busy_reply_gate", "busy_reply_gate_enabled", "Laya 控制中心",
            ],
        },
        {
            "key": "enable_group_nsfw_private_fallback",
            "group": "decision.laya",
            "section": "laya",
            "label": "启用群聊成图审核（Laya 控制中心）",
            "hint": "群聊成图审核总开关：关闭时跳过审核并按原流程发送群图；开启后仅安全图片留在群内，敏感图则移除并按需转私聊投递。",
            "aliases": [
                "启用群聊成图审核", "群聊成图审核", "成图审核总开关", "敏感图审核",
                "敏感图转私聊", "enable_group_nsfw_private_fallback", "Laya 控制中心",
            ],
        },
        {
            "key": "enable_llm_proactive_persona_judge",
            "group": "decision.laya",
            "section": "laya",
            "label": "主动消息人格审校与 Laya 预筛总开关（Laya 控制中心）",
            "hint": "开启后主动消息发送前先经 Laya 毫秒预筛再按需调用人设自评模型把关。",
            "aliases": [
                "主动消息人格审校", "主动开口自评", "主动联系自检", "人设自评",
                "proactive_persona_judge", "enable_llm_proactive_persona_judge", "Laya 控制中心",
            ],
        },
        {
            "key": "proactive_persona_judge_exempt_purposes",
            "group": "decision.laya",
            "section": "laya",
            "label": "主动人格审校豁免用途（Laya 进阶阈值）",
            "hint": "逗号分隔的合法主动契机键（如 greeting,reminder,meal），命中时跳过人设自评直发。",
            "aliases": [
                "主动人格审校豁免用途", "豁免用途", "主动自评豁免",
                "proactive_persona_judge_exempt_purposes", "Laya 控制中心",
            ],
        },
        {
            "key": "proactive_persona_judge_cache_minutes",
            "group": "decision.laya",
            "section": "laya",
            "label": "主动人格审校结果缓存时长（Laya 进阶阈值）",
            "hint": "同场景主动消息人设自评结果的有效缓存分钟数，避免短时间内重复复审。",
            "aliases": [
                "主动人格审校结果缓存时长", "主动自评缓存时长", "人格审校缓存",
                "proactive_persona_judge_cache_minutes", "Laya 控制中心",
            ],
        },
        {
            "key": "group_wakeup_question_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊非点名提问语义唤醒（Laya 控制中心）",
            "hint": "开启后群内非点名提问可进入 Laya 唤醒复核。",
            "aliases": [
                "群聊非点名提问语义唤醒", "提问唤醒", "非点名提问唤醒",
                "group_wakeup_question_enabled", "Laya 控制中心",
            ],
        },
        {
            "key": "group_wakeup_image_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊发图语境语义唤醒（Laya 控制中心）",
            "hint": "开启后群内发图可结合语境进入 Laya 唤醒复核。",
            "aliases": [
                "群聊发图语境语义唤醒", "图片唤醒", "群发图唤醒",
                "group_wakeup_image_enabled", "Laya 控制中心",
            ],
        },
        {
            "key": "group_wakeup_cold_group_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "冷清群聊暖场语义唤醒（Laya 控制中心）",
            "hint": "开启后冷清群聊在合适时机更积极参与暖场复核。",
            "aliases": [
                "冷清群聊暖场语义唤醒", "冷群暖场唤醒", "冷群唤醒",
                "group_wakeup_cold_group_enabled", "Laya 控制中心",
            ],
        },
        {
            "key": "group_interject_reply_now_threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊此刻插话自然度门槛（reply_now）（Laya 进阶阈值）",
            "hint": "Laya 评估此刻自然插话的最低自然度门槛（0.15–0.95，默认 0.58；傲娇高冷克制档建议 0.62）。",
            "aliases": [
                "群聊此刻插话自然度门槛", "插话自然度门槛", "reply_now",
                "group_interject_reply_now_threshold", "Laya 控制中心",
            ],
        },
        {
            "key": "memory_companion_laya",
            "group": "decision.laya",
            "section": "laya",
            "label": "记忆伴侣（我会牢牢记住你）Laya 联动状态",
            "hint": "只读查看记忆伴侣的回忆检索与摘要筛选模式、等待上限、新记忆入库把关方式与单轮回忆凭证校验状态。",
            "selector": '[data-search-key="memory_companion_laya"], [data-laya-mc-card], #layaControlCenter',
            "aliases": [
                "记忆插件 Laya 联动", "记忆伴侣", "recall_gate.mode", "recall_gate.timeout_seconds",
                "memory_capture.write_gate_engine", "enable_p5_b1_recall_gate",
                "summary_worthiness_gate", "memory_companion_laya", "Laya 控制中心",
            ],
        },
        {
            "key": "laya_advanced_thresholds",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 进阶阈值与分类维度（上下文 / 补话 / 表情补片 / 防骚扰 / 审图 / 7 维分类）",
            "hint": "折叠抽屉集中调节决策上下文条数、语义补话等待、表情补片阈值、防骚扰与审图门槛、主动自评参数、私聊接话 3 参数与 7 维核心分类开关。",
            "selector": '[data-laya-collapsible="advanced_thresholds"], #layaControlCenter',
            "aliases": [
                "进阶阈值", "分类维度", "进阶阈值与分类维度", "Laya 阈值",
                "JEV 阈值", "决策维度", "laya_advanced_thresholds", "Laya 控制中心",
            ],
        },
        {
            "key": "private_debounce_semantic_mode",
            "group": "decision.laya",
            "section": "laya",
            "label": "私聊连续输入语义补话（Laya 控制中心）",
            "hint": "对方分多条发消息时，判断这句是否还没说完，避免抢话打断。",
            "aliases": ["私聊连续输入语义补话", "private_debounce_semantic_mode", "Laya 控制中心"],
        },
        {
            "key": "private_reply_decision_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "私聊决定是否回复 / 等待（Laya 控制中心）",
            "hint": "收到纯文本私聊时由 Laya 判断立即回复、短暂等待补充还是礼貌静默，减少抢话与无意义刷屏。",
            "aliases": ["私聊决定是否回复 / 等待", "private_reply_decision_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_wakeup_semantic_review_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊提问与兴趣复核（Laya 控制中心）",
            "hint": "对灰区群聊提问和兴趣候选做 Laya 二次复核，减少误插话。",
            "aliases": ["群聊提问与兴趣复核", "group_wakeup_semantic_review_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_talk_value",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊自然旁听与搭话活跃度（Laya 控制中心）",
            "hint": "没人点名时，活跃度越高越常看群，是否接话还要由 Laya 判断。0 关闭自然看群。AstrBot 主动回复另看全局和当前群的设置。",
            "aliases": ["群聊自然旁听与搭话活跃度", "group_talk_value", "talk_value", "自然看群", "群聊活跃度", "旁听活跃度", "Laya 控制中心"],
        },
        {
            "key": "group_natural_view_without_laya_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "未开 Laya 时也保留低频自然看群（Laya 控制中心）",
            "hint": "默认关闭。只在未启用 Laya 时允许低频旁听，活跃度上限为 0.15。已启用但本轮判断失败时，仅由自然旁听触发的消息会保持静默。",
            "aliases": ["未开 Laya 时也保留低频自然看群", "group_natural_view_without_laya_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_laya_peer_framing_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "Laya 群友同辈视角（去助手审题感）（Laya 控制中心）",
            "hint": "让 Laya 以同群群友而非后台客服的视角理解上下文与接话时机，与「灵动升级」和「群聊参与」双向同步。",
            "aliases": ["Laya 群友同辈视角（去助手审题感）", "group_laya_peer_framing_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_eavesdrop_non_recipient_framing_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊非点名旁听防误认护栏（Zone C）（Laya 控制中心）",
            "hint": "仅在未点名主动群聊插话时在用户侧注明原句是对群友说的而非质问你，自然接梗吐槽而不防御自证；零前缀缓存影响。",
            "aliases": ["群聊非点名旁听防误认护栏（Zone C）", "group_eavesdrop_non_recipient_framing_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_post_gen_freshness_gate_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊生成后时效新鲜度复核（预 TTS 首泡门控）（Laya 控制中心）",
            "hint": "未点名群聊回复在发送首泡与合成语音前由 Laya 复核原话题是否已刷走；过时则 0 文字 0 语音静默放弃，直接 @ 零延迟直通。",
            "aliases": ["群聊生成后时效新鲜度复核（预 TTS 首泡门控）", "group_post_gen_freshness_gate_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_voluntary_silence_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊主模型主动安静旁听（Laya 控制中心）",
            "hint": "允许非点名被唤醒后，若发现当下不适合强行尬聊则主动安静旁听，避免硬接话。",
            "aliases": ["群聊主模型主动安静旁听", "group_voluntary_silence_enabled", "群聊主动沉默", "群聊旁听沉默", "voluntary_silence", "Laya 控制中心"],
        },
        {
            "key": "group_interject_style_preset",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊主动插话风格档位（傲娇高冷克制档）（Laya 控制中心）",
            "hint": "选择主动插话风格预设：支持「傲娇高冷克制档」（约 10 次/天软上限 + 18 分钟基准冷却 + 动态衰减 + reply_now 自然度评估），告别死板 2 次/天锁死。",
            "aliases": ["群聊主动插话风格档位（傲娇高冷克制档）", "傲娇高冷克制档", "主动插话风格档位", "group_interject_style_preset", "Laya 控制中心"],
        },
        {
            "key": "group_interject_dynamic_decay_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊主动插话动态衰减冷却与软上限（Laya 控制中心）",
            "hint": "开启后配合 Laya reply_now 自然度评估按近期频次指数拉长冷却，超过软上限后平滑提高自然度门槛而非硬封死。",
            "aliases": ["群聊主动插话动态衰减冷却与软上限", "动态衰减冷却", "group_interject_dynamic_decay_enabled", "Laya 控制中心"],
        },
        {
            "key": "group_repeat_decision_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "群复读触发决策方式（Laya 控制中心）",
            "hint": "在固定概率、自动优先 Laya 与仅 Laya 语义间切换，纳入全链路一键预设并与「群聊参与 → 复读」实时同步。",
            "aliases": ["群复读触发决策方式", "group_repeat_decision_engine", "触发决策方式", "复读决策方式", "群复读判定引擎", "Laya 控制中心"],
        },
        {
            "key": "runtime.group_banter_fast_path_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊轻快纯聊通道（Laya 意图分流）（Laya 控制中心）",
            "hint": "Laya 单次意图汇总判定为轻松闲聊且无需查记忆或调用工具时，自动下调思考深度或走轻量纯聊通道提速接梗；严肃/求助场景自动回退完整通道。",
            "aliases": ["群聊轻快纯聊通道（Laya 意图分流）", "runtime.group_banter_fast_path_enabled", "group_banter_fast_path_enabled", "Laya 控制中心"],
        },
        {
            "key": "judge_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "防骚扰边界语义分诊（Laya 控制中心）",
            "hint": "私聊入站四类边界分诊（友好玩笑不误拦，越界与骚扰按阶梯处置）。",
            "aliases": ["防骚扰边界语义分诊", "judge_enabled", "防骚扰", "防骚扰语义判断", "骚扰分诊", "边界语义分诊", "Laya 防骚扰", "Laya 控制中心"],
        },
        {
            "key": "harassment.judge_threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "防骚扰判定灵敏度（Laya 进阶阈值）",
            "hint": "Laya 边界语义分诊触发拦截的最低置信度（0.05–0.99，默认 0.7）；数值越低越敏感，越高越保守。",
            "aliases": ["防骚扰判定灵敏度", "harassment.judge_threshold", "judge_threshold", "防骚扰阈值", "骚扰阈值", "边界分诊阈值", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "passive_cadence_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "日常对话防单调节奏（Laya 控制中心）",
            "hint": "避免连续反问、模板客服腔或机械开头，让日常回复节奏更自然。",
            "aliases": ["日常对话防单调节奏", "passive_cadence_engine", "Laya 控制中心"],
        },
        {
            "key": "voice_gate_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "语音触发门控（Laya 控制中心）",
            "hint": "在合成语音前判断当下语境是否合适。",
            "aliases": ["语音触发门控", "voice_gate_engine", "Laya 控制中心"],
        },
        {
            "key": "sticker_gate_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "表情包触发门控（Laya 控制中心）",
            "hint": "在检索、复核并发送表情包前判断当下语境是否合适。",
            "aliases": ["表情包触发门控", "sticker_gate_engine", "Laya 控制中心"],
        },
        {
            "key": "runtime.post_reply_sticker_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊回复后顺手配表情包（Laya 控制中心）",
            "hint": "群里发完文字回复后，用本地表情库瞬间挑一张契合语气的表情包跟在后面（不额外调大模型；遇严肃安慰或对方不喜欢发表情时自动收手）。",
            "aliases": ["群聊回复后顺手配表情包", "runtime.post_reply_sticker_enabled", "post_reply_sticker_enabled", "回复后表情", "表情补片", "顺手配表情", "Laya 控制中心"],
        },
        {
            "key": "runtime.post_reply_sticker_inline_after_text",
            "group": "decision.laya",
            "section": "laya",
            "label": "回复后表情独立延迟纯图气泡 / 同气泡发送（Laya 控制中心）",
            "hint": "默认关闭：自有表情包在文字发出后延迟 2.0–5.5 秒作为独立纯图气泡补发；开启则附在文字气泡末尾同发。",
            "aliases": ["独立延迟表情包", "纯图气泡", "表情延迟发", "同气泡发表情", "runtime.post_reply_sticker_inline_after_text", "post_reply_sticker_inline_after_text", "Laya 控制中心"],
        },
        {
            "key": "visual_gate_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "配图触发门控（Laya 控制中心）",
            "hint": "在主动配图或生图前判断语义场景是否值得出图。",
            "aliases": ["配图触发门控", "visual_gate_engine", "Laya 控制中心"],
        },
        {
            "key": "qq_pre_reply_reaction.picker_mode",
            "group": "decision.laya",
            "section": "laya",
            "label": "QQ 消息气泡贴回应（回复前）（Laya 控制中心）",
            "hint": "回复生成前按入站消息语气动态挑选贴表情（严肃语境自动跳过），或始终用固定表情。",
            "aliases": ["QQ 消息气泡贴回应（回复前）", "qq_pre_reply_reaction.picker_mode", "picker_mode", "Laya 控制中心"],
        },
        {
            "key": "qq_pre_reply_reaction.semantics_mode",
            "group": "decision.laya",
            "section": "laya",
            "label": "回复前贴表情语义模式（Laya 控制中心）",
            "hint": "控制回复前气泡贴表情按情感保留还是仅作「处理中提示」并在回复后撤回（选处理中提示时会屏蔽动态挑表情）。",
            "aliases": ["回复前贴表情语义模式", "qq_pre_reply_reaction.semantics_mode", "semantics_mode", "贴表情语义模式", "processing_ack", "emotional_keep", "Laya 控制中心"],
        },
        {
            "key": "proactive_cadence_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "主动联系开场与去 AI 味节奏（Laya 控制中心）",
            "hint": "挑选更自然的开场姿态，筛查生硬模板感与重复套话。",
            "aliases": ["主动联系开场与去 AI 味节奏", "proactive_cadence_engine", "Laya 控制中心"],
        },
        {
            "key": "qzone_gate_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "QQ 空间说说与评论分流（Laya 控制中心）",
            "hint": "控制生活说说发布前筛查、防小作文收短与低信息评论分流。",
            "aliases": ["QQ 空间说说与评论分流", "qzone_gate_engine", "Laya 控制中心"],
        },
        {
            "key": "background_gate_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "后台状态维护预筛（Laya 控制中心）",
            "hint": "过滤寒暄与低价值对话，决定是否值得触发后台状态刷新（日记选材为 0ms 本地去重，不调用 Laya）。",
            "aliases": ["后台状态维护预筛", "background_gate_engine", "Laya 控制中心"],
        },
        {
            "key": "poke.poke_decision_engine",
            "group": "decision.laya",
            "section": "laya",
            "label": "收到戳一戳智能决策（Laya 控制中心）",
            "hint": "判断收到戳一戳时直接回戳、短句回应、即兴回复还是保持安静。",
            "aliases": ["收到戳一戳智能决策", "poke.poke_decision_engine", "poke_decision_engine", "Laya 控制中心"],
        },
        {
            "key": "poke.context_reply_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊拍一拍上下文接话（Laya 控制中心）",
            "hint": "开启后，群里被拍一拍时 Laya 会结合最近几条群聊语境（poke_context_gate）决定要不要顺口接一句；关闭则只做基础拍一拍回应。",
            "aliases": ["群聊拍一拍上下文接话", "poke.context_reply_enabled", "context_reply_enabled", "拍一拍上下文接话", "戳一戳接话", "poke_context_gate", "Laya 控制中心"],
        },
        {
            "key": "poke.super_poke_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "五连戳彩蛋反击（Laya 控制中心）",
            "hint": "开启后，收到戳一戳时可根据氛围或概率触发俏皮五连反戳彩蛋（关闭时保留彩蛋参数）。",
            "aliases": ["五连戳彩蛋反击", "poke.super_poke_enabled", "super_poke_enabled", "Laya 控制中心"],
        },
        {
            "key": "poke.super_poke_trigger_mode",
            "group": "decision.laya",
            "section": "laya",
            "label": "五连戳彩蛋触发方式（Laya 控制中心）",
            "hint": "选择由 Laya 双头语义判断（poke_back_intensity）自然触发、语义加概率混合触发，或仅按固定彩蛋概率触发。",
            "aliases": ["五连戳彩蛋触发方式", "poke.super_poke_trigger_mode", "super_poke_trigger_mode", "Laya 控制中心"],
        },
        {
            "key": "qq_pre_reply_reaction.channel_scope",
            "group": "decision.laya",
            "section": "laya",
            "label": "回复前气泡贴表情适用渠道（Laya 控制中心）",
            "hint": "切换回复前贴表情适用于仅群聊或群聊与私聊通用。",
            "aliases": ["贴表情适用渠道", "气泡表情渠道", "channel_scope", "qq_pre_reply_reaction.channel_scope", "Laya 控制中心"],
        },
        {
            "key": "qq_pre_reply_reaction.turn_note_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "回复前贴表情后告知主模型（Laya 控制中心）",
            "hint": "贴上情感气泡表情后在用户尾注里告知主模型，避免重复表达且不破坏缓存。",
            "aliases": ["告知主模型已贴表情", "贴表情回传提示", "turn_note_enabled", "qq_pre_reply_reaction.turn_note_enabled", "Laya 控制中心"],
        },
        {
            "key": "private_reply_decision_min_confidence",
            "group": "decision.laya",
            "section": "laya",
            "label": "私聊接话 · 最低把握（Laya 进阶阈值）",
            "hint": "判定等待或静默所需的最低置信把握，低于此值将保守直接回复（0.50–1.00，默认 0.70）。",
            "aliases": ["私聊接话 · 最低把握", "private_reply_decision_min_confidence", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "private_reply_decision_wait_seconds",
            "group": "decision.laya",
            "section": "laya",
            "label": "私聊接话 · 等待秒数（Laya 进阶阈值）",
            "hint": "判断对方尚未说完时额外等待补句的秒数，到期自动恢复回复（1–90 秒，默认 8 秒）。",
            "aliases": ["私聊接话 · 等待秒数", "private_reply_decision_wait_seconds", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "private_reply_decision_max_silent_per_hour",
            "group": "decision.laya",
            "section": "laya",
            "label": "私聊接话 · 每小时最多沉默（Laya 进阶阈值）",
            "hint": "单个私聊窗口每小时最多因简短附和而自动静默的次数上限（1–12 次，默认 3 次）。",
            "aliases": ["私聊接话 · 每小时最多沉默", "private_reply_decision_max_silent_per_hour", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "private_debounce_semantic.maximum_wait_ms",
            "group": "decision.laya",
            "section": "laya",
            "label": "语义补话最长等待时长（Laya 进阶阈值）",
            "hint": "同时作用于 Laya 与本地 ONNX 语义防抖：判定「对方还没说完」时累计最多等待的毫秒数（10–120000 毫秒，默认 15000）。",
            "aliases": ["语义补话最长等待时长", "private_debounce_semantic.maximum_wait_ms", "semantic_debounce_maximum_wait_ms", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "private_debounce_semantic.threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "ONNX 语义防抖完整性门槛（Laya 进阶阈值）",
            "hint": "仅在切换为「本地 ONNX」防抖模式时生效：完整性打分低于此值认为话未说完并继续等待（0.05–1.00，默认 0.80）。",
            "aliases": ["ONNX 语义防抖完整性门槛", "private_debounce_semantic.threshold", "semantic_debounce_threshold", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "private_debounce_semantic.inference_timeout_ms",
            "group": "decision.laya",
            "section": "laya",
            "label": "ONNX 语义防抖推理超时（Laya 进阶阈值）",
            "hint": "仅在「本地 ONNX」模式下生效：单次本地推理超过该毫秒数即放弃并回退普通静默防抖（10–10000 毫秒，默认 1500）。",
            "aliases": ["ONNX 语义防抖推理超时", "private_debounce_semantic.inference_timeout_ms", "semantic_debounce_inference_timeout_ms", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "runtime.group_banter_fast_path_max_turns",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊纯聊通道保留上下文轮数（Laya 进阶阈值）",
            "hint": "与「群聊轻快纯聊通道」联动：走轻量纯聊通道时最多保留的近景群聊轮数（12–60 轮，默认 30 轮）。",
            "aliases": ["群聊纯聊通道保留上下文轮数", "runtime.group_banter_fast_path_max_turns", "group_banter_fast_path_max_turns", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_conversation_followup_enabled",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊允许非点名连续续接（Laya 进阶阈值）",
            "hint": "与「群聊连续接话置信阈值」联动：开启后允许 Laya 在上一轮互动后的窗口期内判断自然续接。",
            "aliases": ["群聊允许非点名连续续接", "group_conversation_followup_enabled", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_conversation_followup_seconds",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊非点名续接有效时间（Laya 进阶阈值）",
            "hint": "距上次实际回复多少秒内仍允许非点名续接（15–1800 秒，默认 120 秒）。",
            "aliases": ["群聊非点名续接有效时间", "group_conversation_followup_seconds", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_conversation_followup_max_turns",
            "group": "decision.laya",
            "section": "laya",
            "label": "每次唤醒最多自动续接轮数（Laya 进阶阈值）",
            "hint": "单次被唤醒后允许自动非点名续接的最大轮数上限（1–12 轮，默认 3 轮）。",
            "aliases": ["每次唤醒最多自动续接轮数", "group_conversation_followup_max_turns", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_wakeup_debounce_pending_penalty",
            "group": "decision.laya",
            "section": "laya",
            "label": "待回复期间兴趣降权比例（Laya 进阶阈值）",
            "hint": "群聊已有消息在等待回复期间，对新冒出兴趣话题的参与倾向降权百分比（0–100%，默认 65%）。",
            "aliases": ["待回复期间兴趣降权比例", "group_wakeup_debounce_pending_penalty", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "runtime.post_reply_sticker_min_score",
            "group": "decision.laya",
            "section": "laya",
            "label": "顺手配表情最低契合度（Laya 进阶阈值）",
            "hint": "群聊文字回复与本地表情包的语义相似度达到此分数才允许补发；数值越低越容易配图，越高越克制（0.00–1.00，默认 0.74）。",
            "aliases": ["顺手配表情最低契合度", "runtime.post_reply_sticker_min_score", "post_reply_sticker_min_score", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "runtime.post_reply_sticker_probability",
            "group": "decision.laya",
            "section": "laya",
            "label": "顺手配表情触发概率（Laya 进阶阈值）",
            "hint": "语义契合度达标后按此概率补发表情包，避免每条文字回复都跟表情刷屏（0.00–1.00，默认 0.38）。",
            "aliases": ["顺手配表情触发概率", "runtime.post_reply_sticker_probability", "post_reply_sticker_probability", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "runtime.post_reply_sticker_aesthetic_min_alignment",
            "group": "decision.laya",
            "section": "laya",
            "label": "借用表情画风美学契合下限（Laya 进阶阈值）",
            "hint": "群聊顺手借用表情开启美学门禁时，借用表情与角色自有表情质心及当前语境的最低契合度（0.00–1.00，默认 0.32）。",
            "aliases": ["借用表情画风美学契合下限", "runtime.post_reply_sticker_aesthetic_min_alignment", "post_reply_sticker_aesthetic_min_alignment", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "proactive_persona_judge_threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "主动开场人格自检及格分（Laya 进阶阈值）",
            "hint": "主动草稿经 Laya 预筛打分达到此分数即直接放行，跳过重型自评大模型（0–100 分，默认 62 分）。",
            "aliases": ["主动开场人格自检及格分", "proactive_persona_judge_threshold", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_nsfw_image_review_min_confidence",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊敏感图审核最低置信度（Laya 进阶阈值）",
            "hint": "多模态审图门控的安全判定最低把握，低于此值按未知或不安全保守处理（0.00–1.00，默认 0.70）。",
            "aliases": ["群聊敏感图审核最低置信度", "group_nsfw_image_review_min_confidence", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_nsfw_image_review_timeout_seconds",
            "group": "decision.laya",
            "section": "laya",
            "label": "群聊敏感图审核超时上限（Laya 进阶阈值）",
            "hint": "多模态审图门控等待超时后按安全兜底策略转私聊或拦截（3.0–30.0 秒，默认 8.0 秒）。",
            "aliases": ["群聊敏感图审核超时上限", "group_nsfw_image_review_timeout_seconds", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_repeat_laya_confidence_threshold",
            "group": "decision.laya",
            "section": "laya",
            "label": "群复读 Laya 触发置信门槛（Laya 进阶阈值）",
            "hint": "Laya 判定把握达到该门槛才允许跟读或打断，保持自然克制（0.30–0.95，默认 0.60）。",
            "aliases": ["群复读 Laya 触发置信门槛", "group_repeat_laya_confidence_threshold", "进阶阈值", "Laya 控制中心"],
        },
        {
            "key": "group_repeat_interrupt_cooldown_minutes",
            "group": "decision.laya",
            "section": "laya",
            "label": "群复读打断冷却间隔（Laya 进阶阈值）",
            "hint": "本群刚打断过一次复读后，至少间隔多少分钟才允许再次打断（0–60 分钟，0 为不限冷却，默认 5 分钟）。",
            "aliases": ["群复读打断冷却间隔", "group_repeat_interrupt_cooldown_minutes", "进阶阈值", "Laya 控制中心"],
        },
    ]


def build_static_cold_search_catalog() -> dict[str, Any]:
    """Build deterministic, secret-free static cold-start search catalog for build-time bundling.

    Strips runtime-only ``current_value`` booleans so the generated JS bundle stays
    100% deterministic and never embeds live host state; live ``GET search/catalog``
    transparently upgrades boolean status badges once connected.
    """
    catalog = build_search_catalog(controller=None)
    static_plugin_items: list[dict[str, Any]] = []
    for item in catalog.get("plugin_config", ()):
        cleaned = {k: v for k, v in item.items() if k != "current_value"}
        static_plugin_items.append(cleaned)
    return {
        **catalog,
        "plugin_config": static_plugin_items,
    }


def _cottage_config_items() -> list[dict[str, Any]]:
    """Expose declared metadata for cottage-owned hidden runtime knobs routed in search."""
    if not CONF_SCHEMA_PATH.is_file():
        return []
    schema = _read_json(CONF_SCHEMA_PATH)
    all_leaves = _walk_schema_leaves(schema, expose_invisible_sections=frozenset({"runtime"}))
    cottage_paths = frozenset({"runtime.diary_backfill_max_days", "runtime.qzone_life_publish_diary_lookback_days"})
    return [
        {k: v for k, v in item.items() if k not in {"default", "description", "section_hint"}}
        for item in all_leaves
        if item.get("path") in cottage_paths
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
        "cottage_config": _cottage_config_items(),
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
