"""Role-resolved and static assembly previews for system prompt blocks."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import difflib
import hashlib

from companion_v2.conversation.private_reply_context import INSTRUCTION as PRIVATE_REPLY_INSTRUCTION
from companion_v2.proactive.configuration import PURPOSES as PROACTIVE_PURPOSES
from companion_v2.proactive.prompts import (
    PURPOSE_INSTRUCTIONS as PROACTIVE_PURPOSE_INSTRUCTIONS,
    RHYTHM_FACTS_INSTRUCTION as PROACTIVE_RHYTHM_FACTS_INSTRUCTION,
    RHYTHM_INSTRUCTION as PROACTIVE_RHYTHM_INSTRUCTION,
    resolve_purpose_guidance,
)
from companion_v2.role_work.state.cycle_prompts import MAINTENANCE as CYCLE_FORMAT

from . import background_rules as rules
from .catalog import ENTRY_BY_KEY, FIELD_DEFAULTS


INJECTION_SLOT_LABELS = {
    "system": "System 规则",
    "user_context": "本轮 User 上下文",
    "round_guidance": "主动本轮指导",
    "task_prompt": "任务与人格前缀",
}

PURPOSE_BUCKET_SECTIONS = {
    "affection": "bond",
    "care": "bond",
    "play": "bond",
    "repair": "bond",
    "chat": "bond",
    "greeting": "daily",
    "followup": "daily",
    "invitation": "daily",
    "reminder": "daily",
    "meal": "daily",
    "life": "share",
    "creation": "share",
    "news": "share",
    "environment": "share",
    "screen": "share",
}

_PROACTIVE_SCENES = frozenset({"contact", "contact-plan", "contact-write"})


def _jump_setting(group, section, field, *, label=""):
    source_field = f"{group}.{field}"
    return {
        "kind": "setting",
        "group": group,
        "section": section,
        "field": field,
        "label": label or source_field,
    }


def _jump_system_prompt(key):
    source_field = f"system.prompts.{key}"
    return {
        "kind": "system_prompt",
        "key": key,
        "field": source_field,
        "label": source_field,
    }


def _setting(key, condition="", *, condition_key="", injection_slot="system", trigger_condition=""):
    block = {
        "key": key,
        "label": ENTRY_BY_KEY[key].label,
        "condition": condition,
        "injection_slot": injection_slot,
        "trigger_condition": trigger_condition or condition,
    }
    if condition_key:
        block["condition_key"] = condition_key
    return block


def _fixed(label, text, condition="", *, condition_key="", injection_slot="system", trigger_condition=""):
    block = {
        "label": label,
        "fixed": text.strip(),
        "condition": condition,
        "injection_slot": injection_slot,
        "trigger_condition": trigger_condition or condition,
    }
    if condition_key:
        block["condition_key"] = condition_key
    return block


def _material(
    label,
    text,
    condition="",
    *,
    injection_slot="user_context",
    trigger_condition="",
    source_field="",
    jump_target=None,
):
    block = {
        "label": label,
        "placeholder": text,
        "condition": condition,
        "injection_slot": injection_slot,
        "trigger_condition": trigger_condition or condition,
    }
    if source_field:
        block["source_field"] = source_field
    if jump_target:
        block["jump_target"] = jump_target
    return block


def _dynamic(dynamic_kind, label, *, injection_slot, condition="", trigger_condition=""):
    return {
        "dynamic_kind": dynamic_kind,
        "label": label,
        "condition": condition,
        "injection_slot": injection_slot,
        "trigger_condition": trigger_condition or condition,
    }


def _scene(key, label, *blocks):
    return {"key": key, "label": label, "blocks": blocks}


def estimate_tokens(text: str) -> int:
    """Estimate token footprint with CJK vs non-CJK character weighting."""
    if not isinstance(text, str) or not text:
        return 0
    cjk = sum(
        1
        for ch in text
        if ("\u4e00" <= ch <= "\u9fff")
        or ("\u3000" <= ch <= "\u303f")
        or ("\uff00" <= ch <= "\uffef")
    )
    other = len(text) - cjk
    return max(1, int(round(cjk * 1.15 + other / 3.8)))


def build_preview():
    """Static scene topology with runtime templates, injection slots, and material placeholders."""
    identity = _material(
        "角色设定与任务提示",
        "[所选角色的人格] [模型任务提示]",
        injection_slot="task_prompt",
        trigger_condition="每次后台模型调用",
    )
    contact_material = _material(
        "当轮事实材料",
        "[联系由头与目的] [今日已发次数与每日上限] [对方近期回应状态] [时区与时间] [已授权的对话历史、回执和来源]",
        injection_slot="user_context",
        trigger_condition="每次主动联系（事实材料与来源核验始终保留）",
    )
    contact_options = _material(
        "来源边界与可用能力",
        "[来源核验边界] [话题去重窗口] [语音 / 表情包 / 戳一戳等可用能力]",
        "随来源和发送能力变化",
        injection_slot="round_guidance",
        trigger_condition="随本轮来源类型与已启用的互动能力变化",
    )
    contact_style = _material(
        "主动表达与篇幅",
        "[主动表达模板] [篇幅与风格补充]",
        "由主动联系设置控制",
        injection_slot="system",
        trigger_condition="主动联系表达模板与篇幅设置",
        source_field="proactive.contact.expression_prompt",
        jump_target=_jump_setting("proactive.contact", "prompts", "expression_prompt"),
    )
    contact_image = _setting(
        "contact_image",
        "本轮生图可用",
        injection_slot="round_guidance",
        trigger_condition="主动联系 · 本轮随消息生图可用时",
    )
    greetings = (
        _setting(
            "contact_greeting",
            "日常问候机会",
            condition_key="daily_greeting",
            injection_slot="round_guidance",
            trigger_condition="主动联系 · 问候目的或早/午/晚日常问候窗口",
        ),
        _setting(
            "contact_night_greeting",
            "夜间问候机会",
            condition_key="night_greeting",
            injection_slot="round_guidance",
            trigger_condition="主动联系 · 深夜低压力问候窗口",
        ),
    )
    proactive_state = _dynamic(
        "proactive_role_state",
        "角色状态注入 · 主动联系",
        injection_slot="user_context",
        condition="由角色状态注入模式与表达强度控制",
    )
    proactive_purpose = _dynamic(
        "proactive_purpose_guidance",
        "本轮目的表达指导（round_guidance）",
        injection_slot="round_guidance",
        condition="按各主动联系契机独立设置：沿用默认 / 自定义 / 关闭",
    )
    proactive_rhythm = _dynamic(
        "proactive_rhythm_guidance",
        "主动联系节奏说明（round_guidance）",
        injection_slot="round_guidance",
        condition="单阶段主动联系 · 随所选目的引导模式裁剪换话题与提问提示",
    )
    return (
        _scene(
            "reply",
            "普通聊天",
            _material(
                "宿主会话",
                "[AstrBot 人格] [宿主历史]",
                injection_slot="task_prompt",
                trigger_condition="每次普通聊天（宿主会话前缀）",
            ),
            _setting("reply_style", trigger_condition="每次普通私聊与群聊"),
            _setting("reply_policy", trigger_condition="每次普通私聊与群聊"),
            _fixed("私聊时序协议", PRIVATE_REPLY_INSTRUCTION, trigger_condition="每次普通聊天（固定协议）"),
            _setting("background", trigger_condition="存在任意陪伴背景材料时"),
            _setting("memory", "私聊记忆可用", trigger_condition="私聊记忆材料可用时"),
            _setting("relationship", "当前私聊相处资料可用", trigger_condition="当前私聊相处资料可用时"),
            _setting("knowledge", "角色知识可用", trigger_condition="角色知识材料可用时"),
            _setting(
                "reply_time_style",
                "感知中启用了当前时间",
                condition_key="current_time",
                trigger_condition="感知设置启用「当前时间」时",
            ),
            _dynamic(
                "reply_role_state",
                "角色状态注入 · 普通私聊",
                injection_slot="user_context",
                condition="由普通私聊状态注入模式与表达强度控制",
            ),
            _dynamic(
                "reply_life_records",
                "生活记录（阅读记录与日记/梦境）",
                injection_slot="user_context",
                condition="由日记与生活设置独立控制，不受状态仅感受模式影响",
            ),
            _setting(
                "reply_life",
                "普通私聊中含活动、阅读、日记或梦境资料",
                injection_slot="user_context",
                trigger_condition="普通私聊的生活记录可用时",
            ),
            _material(
                "私聊与感知材料",
                "[当前时间] [主动消息回执] [本轮原话]",
                "取量由感知设置控制",
                injection_slot="user_context",
                trigger_condition="每轮普通私聊 · 由感知设置控制取量",
                source_field="conversation.perception.calendar_enabled",
                jump_target=_jump_setting("conversation.perception", "environment", "calendar_enabled"),
            ),
            _setting(
                "reply_cycle",
                "私聊材料含适用的周期时间线。默认附带当前阶段建议",
                condition_key="state_cycle",
                injection_slot="user_context",
                trigger_condition="状态设置开启周期模拟且私聊材料含适用周期时间线时",
            ),
            _setting("voice_rules", "本轮由模型编写语音标签", trigger_condition="本轮启用陪伴语音且由模型写标签时"),
            _setting("voice_drama", "使用 Drama 3 朗读", trigger_condition="本轮朗读引擎为 FishAudio Drama 3 时"),
            _setting("voice_s3_pro", "使用 S3 Pro 朗读", trigger_condition="语音模型为 Fish Audio S3 Pro 时"),
            _setting("voice_indextts", "使用 IndexTTS2 朗读", trigger_condition="本轮朗读引擎为 IndexTTS2 时"),
            _setting("voice_breeze", "使用 Breeze 朗读", trigger_condition="本轮朗读引擎为 Breeze 时"),
        ),
        _scene(
            "contact",
            "主动联系 · 单阶段",
            identity,
            _setting("contact_compose", trigger_condition="主动联系 · 单阶段生成"),
            _fixed("材料归属", rules.CONTACT_EVIDENCE, trigger_condition="每次主动联系（固定安全边界）"),
            _fixed("输出协议", rules.CONTACT_FORMAT, trigger_condition="每次主动联系（固定 send/skip JSON 协议）"),
            _setting("contact_continuity", trigger_condition="主动联系 · 话题承接与收尾判断"),
            contact_style,
            contact_material,
            proactive_state,
            proactive_purpose,
            proactive_rhythm,
            contact_options,
            contact_image,
            *greetings,
        ),
        _scene(
            "contact-plan",
            "主动联系 · 规划",
            identity,
            _setting("contact_plan", trigger_condition="主动联系 · 双阶段规划"),
            _fixed("材料归属", rules.CONTACT_EVIDENCE, trigger_condition="每次主动规划（固定安全边界）"),
            _fixed("输出协议", rules.CONTACT_PLAN_FORMAT, trigger_condition="每次主动规划（固定 JSON 协议）"),
            _setting("contact_continuity", trigger_condition="主动联系 · 规划阶段话题承接"),
            contact_material,
            proactive_state,
            proactive_purpose,
            contact_options,
        ),
        _scene(
            "contact-write",
            "主动联系 · 写作",
            identity,
            _setting("contact_write", trigger_condition="主动联系 · 双阶段写作"),
            _fixed("材料归属", rules.CONTACT_EVIDENCE, trigger_condition="每次主动写作（固定安全边界）"),
            _fixed("输出协议", rules.CONTACT_WRITE_FORMAT, trigger_condition="每次主动写作（固定 JSON 协议）"),
            contact_style,
            contact_material,
            proactive_state,
            _material(
                "规划结果",
                "[本次切口、依据和需要避开的旧话题]",
                "规划决定发送时",
                injection_slot="user_context",
                trigger_condition="双阶段规划决定 send 时注入",
            ),
            proactive_purpose,
            contact_options,
            contact_image,
            *greetings,
        ),
        _scene(
            "proactive-judge",
            "主动联系 · 发送前自检",
            identity,
            _setting(
                "proactive_judge",
                "开启主动发送前人格自检时",
                condition_key="proactive_judge",
                trigger_condition="开启主动发送前人格自检时",
            ),
            _fixed(
                "输出协议",
                rules.PROACTIVE_JUDGE_FORMAT,
                "开启主动发送前人格自检时",
                condition_key="proactive_judge",
                trigger_condition="开启主动发送前人格自检时（固定 JSON 协议）",
            ),
            _setting("contact_continuity", trigger_condition="主动发送前自检 · 重复与承接核验"),
            _material(
                "草稿与核验材料",
                "[待检草稿] [联系由头与时区] [近期问答与已发消息] [角色状态]",
                injection_slot="user_context",
                trigger_condition="发送前人格自检调用时",
            ),
        ),
        _scene(
            "state",
            "状态维护",
            identity,
            _setting("state_maintenance", trigger_condition="后台角色状态维护（完整数值与时间线保持不变）"),
            _fixed("状态归属", rules.STATE_EVIDENCE, trigger_condition="后台角色状态维护（固定归属边界）"),
            _fixed("输出协议", rules.STATE_MAINTENANCE_FORMAT, trigger_condition="后台角色状态维护（固定 JSON 协议）"),
            _fixed(
                "周期输出协议",
                CYCLE_FORMAT,
                "周期模拟开启",
                condition_key="state_cycle",
                trigger_condition="状态设置开启周期模拟时",
            ),
            _setting(
                "state_cycle",
                "周期适用性符合时加入。默认模式也加入当前已识别阶段的建议",
                condition_key="state_cycle",
                trigger_condition="状态设置开启周期模拟且适用性符合时",
            ),
            _setting(
                "state_expression",
                "至少一项已启用的状态配置填写了表达偏好",
                condition_key="state_expression",
                trigger_condition="已启用状态项填写了表达引导时",
            ),
            _material(
                "关闭的项目与心情格式",
                "[当轮停用的模拟字段] [心情结构]",
                "随角色设置变化",
                injection_slot="round_guidance",
                trigger_condition="随状态维护启用字段变化",
            ),
            _setting("state_mood", "心情模拟开启", condition_key="state_mood", trigger_condition="状态设置开启心情模拟时"),
            _material(
                "数值与任务条件",
                "[心情范围或保留数值] [技能说明] [对话干预说明]",
                "随本轮条件变化",
                injection_slot="round_guidance",
                trigger_condition="后台维护本轮动态回落区间与触发条件",
            ),
            _material(
                "本轮维护材料",
                "[当前时区与日程] [带原时间的历史状态] [当前阶段的配置偏好] [近期互动] [执行回执]",
                injection_slot="user_context",
                trigger_condition="每次后台状态维护",
            ),
        ),
        _scene(
            "diary",
            "日记",
            identity,
            _setting("journal_common", trigger_condition="每次日记生成"),
            _fixed("素材归属", rules.JOURNAL_EVIDENCE, trigger_condition="每次日记生成（固定素材边界）"),
            _setting("journal_diary", trigger_condition="每次日记生成"),
            _fixed("输出协议", rules.JOURNAL_DIARY_FORMAT, trigger_condition="每次日记生成（固定 JSON 协议）"),
            _setting("journal_derivatives", "同轮提取日记摘要时", trigger_condition="日记写作开启同轮提取摘要时"),
            _material(
                "写作材料",
                "[目标日期] [入选素材] [近期日记] [角色写作偏好]",
                injection_slot="user_context",
                trigger_condition="每次日记生成",
            ),
        ),
        _scene(
            "dream",
            "梦境",
            identity,
            _setting("journal_common", trigger_condition="每次梦境生成"),
            _fixed("素材归属", rules.JOURNAL_EVIDENCE, trigger_condition="每次梦境生成（固定素材边界）"),
            _setting("journal_dream", trigger_condition="每次梦境生成"),
            _fixed("输出协议", rules.JOURNAL_DREAM_FORMAT, trigger_condition="每次梦境生成（固定 JSON 协议）"),
            _setting("journal_derivatives", "同轮提取梦境摘要时", trigger_condition="梦境写作开启同轮提取摘要时"),
            _material(
                "写作材料",
                "[目标日期] [入选素材] [近期梦境] [梦境题材和余韵设置]",
                injection_slot="user_context",
                trigger_condition="每次梦境生成",
            ),
        ),
        _scene(
            "journal-derivatives",
            "日记与梦境 · 摘要",
            identity,
            _setting("journal_derivatives", trigger_condition="每次日记/梦境摘要整理"),
            _fixed("素材归属", rules.JOURNAL_EVIDENCE, trigger_condition="每次摘要整理（固定素材边界）"),
            _fixed("输出协议", rules.JOURNAL_DERIVE_FORMAT, trigger_condition="每次摘要整理（固定 JSON 协议）"),
            _material(
                "原文",
                "[已保存的日记或梦境]",
                injection_slot="user_context",
                trigger_condition="每次摘要整理",
            ),
        ),
    )


def _evaluate_condition(condition_key, *, perception_values, proactive_values, state_values):
    """Return ``(feature_active, inactive_reason)`` against available role settings."""
    if not condition_key:
        return True, ""
    if condition_key == "current_time" and isinstance(perception_values, dict):
        if perception_values.get("current_time_enabled") is False:
            return False, "感知设置中已关闭当前时间"
    elif condition_key == "daily_greeting" and isinstance(proactive_values, dict):
        if proactive_values.get("enable_daily_greetings") is False:
            return False, "主动联系设置中已关闭日常问候"
    elif condition_key == "night_greeting" and isinstance(proactive_values, dict):
        if proactive_values.get("allow_insomnia_night_message") is False:
            return False, "主动联系设置中已关闭夜间问候"
    elif condition_key == "proactive_judge" and isinstance(proactive_values, dict):
        if proactive_values.get("enable_llm_proactive_persona_judge") is False:
            return False, "主动联系设置中已关闭发送前人格自检"
    elif condition_key == "state_cycle" and isinstance(state_values, dict):
        if state_values.get("cycle_enabled") is False:
            return False, "状态设置中已关闭周期模拟"
    elif condition_key == "state_mood" and isinstance(state_values, dict):
        if state_values.get("mood_enabled") is False:
            return False, "状态设置中已关闭心情模拟"
    elif condition_key == "state_expression" and isinstance(state_values, dict):
        expr_keys = (
            ("energy_enabled", "energy_expression_prompt"),
            ("hunger_enabled", "hunger_expression_prompt"),
            ("health_enabled", "health_expression_prompt"),
        )
        if any(prompt_key in state_values for _, prompt_key in expr_keys):
            has_prompt = any(
                state_values.get(enabled_key, True) is not False
                and isinstance(state_values.get(prompt_key), str)
                and bool(state_values[prompt_key].strip())
                for enabled_key, prompt_key in expr_keys
            )
            if not has_prompt:
                return False, "当前未填写已启用状态的表达偏好"
    return True, ""


def _resolve_state_injection_block(block, *, state_values, field_name, channel_label):
    values = state_values if isinstance(state_values, Mapping) else {}
    enabled = values.get("enabled", True) is not False
    raw_mode = values.get(field_name, "full")
    mode = raw_mode if raw_mode in ("full", "feeling_only") else "full"
    raw_intensity = values.get("humanized_state_intensity", 50)
    intensity = raw_intensity if type(raw_intensity) is int and 0 <= raw_intensity <= 100 else 50
    slot = block["injection_slot"]
    slot_label = INJECTION_SLOT_LABELS[slot]

    if not enabled:
        source_field = "role.state.enabled"
        return {
            "dynamic_kind": block["dynamic_kind"],
            "label": block["label"],
            "placeholder": "",
            "condition": block.get("condition", ""),
            "trigger_condition": f"{channel_label} · 后台状态维护已关闭",
            "injection_slot": slot,
            "injection_slot_label": slot_label,
            "kind": "placeholder",
            "state": "disabled",
            "active": False,
            "feature_active": False,
            "inactive_reason": "状态设置中已关闭后台状态维护",
            "text": "",
            "chars": 0,
            "raw_chars": 0,
            "estimated_tokens": 0,
            "editable": True,
            "source_field": source_field,
            "edit_target": source_field,
            "jump_target": _jump_setting("role.state", "home", "enabled"),
        }

    feeling_only = mode == "feeling_only" or intensity == 0
    if feeling_only:
        if mode == "feeling_only":
            source_field = f"role.state.{field_name}"
            jump_target = _jump_setting("role.state", "home", field_name)
            trigger = f"{channel_label} · 状态注入模式 = 仅带当前感受" + (
                "（表达强度 0）" if intensity == 0 else ""
            )
        else:
            source_field = "role.state.humanized_state_intensity"
            jump_target = _jump_setting("role.state", "intensity", "humanized_state_intensity")
            trigger = f"{channel_label} · 状态表达强度 = 0（自动仅带主观感受，省略数值与数值说明）"
        text = (
            "仅带当前主观感受（清醒/入睡状态、主观心情文案、困倦/体感与有效症状；缺失项自动省略）。"
            "已自动省略四轴情绪数值（joy/anger/sorrow/fear、基线/强度）、睡眠压力/清醒分钟/睡眠债与周期数值时间线及对应数值说明。"
        )
        return {
            "dynamic_kind": block["dynamic_kind"],
            "label": block["label"],
            "placeholder": text,
            "condition": block.get("condition", ""),
            "trigger_condition": trigger,
            "injection_slot": slot,
            "injection_slot_label": slot_label,
            "kind": "placeholder",
            "state": "custom",
            "active": True,
            "feature_active": True,
            "inactive_reason": "",
            "text": text,
            "chars": len(text),
            "raw_chars": len(text),
            "estimated_tokens": 0,
            "editable": True,
            "source_field": source_field,
            "edit_target": source_field,
            "jump_target": jump_target,
        }

    raw_cycle_hint = values.get("reply_cycle_hint_mode", "default")
    cycle_hint_mode = raw_cycle_hint if raw_cycle_hint in ("default", "phase_preference", "off") else "default"
    cycle_hint_extra = {"cycle_hint_mode": cycle_hint_mode} if field_name == "reply_state_injection_mode" else {}

    if field_name == "reply_state_injection_mode" and cycle_hint_mode != "default":
        source_field = "role.state.reply_cycle_hint_mode"
        jump_target = _jump_setting("role.state", "cycle", "reply_cycle_hint_mode")
        if cycle_hint_mode == "phase_preference":
            trigger = f"{channel_label} · 完整状态模式（表达强度 {intensity}/100 · 周期阶段建议 = 仅用角色阶段偏好，省略内置阶段建议）"
            text = (
                f"完整状态注入（表达强度 {intensity}/100）；普通私聊仅使用角色在周期设置中填写的阶段偏好"
                "（同轮只出现 1 次），已省略内置阶段建议句，后台状态维护不受影响。"
            )
        else:
            trigger = f"{channel_label} · 完整状态模式（表达强度 {intensity}/100 · 周期阶段建议 = 关闭额外阶段建议，保留当前感受）"
            text = (
                f"完整状态注入（表达强度 {intensity}/100）；普通私聊已关闭周期额外阶段建议与内置阶段句，"
                "仍完整保留后台维护记录的当前主观感受，后台状态维护不受影响。"
            )
        return {
            "dynamic_kind": block["dynamic_kind"],
            "label": block["label"],
            "placeholder": text,
            "condition": block.get("condition", ""),
            "trigger_condition": trigger,
            "injection_slot": slot,
            "injection_slot_label": slot_label,
            "kind": "placeholder",
            "state": "custom",
            "active": True,
            "feature_active": True,
            "inactive_reason": "",
            "text": text,
            "chars": len(text),
            "raw_chars": len(text),
            "estimated_tokens": 0,
            "editable": True,
            "source_field": source_field,
            "edit_target": source_field,
            "jump_target": jump_target,
            **cycle_hint_extra,
        }

    source_field = f"role.state.{field_name}"
    text = (
        f"完整状态注入（含精力数值、四轴情绪数值与回归参考、sleep_pressure/清醒分钟/睡眠债、"
        f"周期时间线及对应数值说明；当前状态表达强度 {intensity}/100）。"
    )
    return {
        "dynamic_kind": block["dynamic_kind"],
        "label": block["label"],
        "placeholder": text,
        "condition": block.get("condition", ""),
        "trigger_condition": f"{channel_label} · 完整状态模式（表达强度 {intensity}/100）",
        "injection_slot": slot,
        "injection_slot_label": slot_label,
        "kind": "placeholder",
        "state": "default",
        "active": True,
        "feature_active": True,
        "inactive_reason": "",
        "text": text,
        "chars": len(text),
        "raw_chars": len(text),
        "estimated_tokens": 0,
        "editable": True,
        "source_field": source_field,
        "edit_target": source_field,
        "jump_target": _jump_setting("role.state", "home", field_name),
        **cycle_hint_extra,
    }


def _resolve_life_records_block(block, *, life_values):
    values = life_values if isinstance(life_values, Mapping) else {}
    enabled = values.get("enabled", True) is not False
    diary_enabled = values.get("diary_enabled", True) is not False
    slot = block["injection_slot"]
    slot_label = INJECTION_SLOT_LABELS[slot]
    source_field = "role.life.diary_enabled" if enabled else "role.life.enabled"
    field_name = "diary_enabled" if enabled else "enabled"
    jump_target = _jump_setting("life", "journal" if enabled else "master", field_name, label=source_field)
    if not enabled:
        return {
            "dynamic_kind": block["dynamic_kind"],
            "label": block["label"],
            "placeholder": "",
            "condition": block.get("condition", ""),
            "trigger_condition": "日记与生活总开关已关闭",
            "injection_slot": slot,
            "injection_slot_label": slot_label,
            "kind": "placeholder",
            "state": "disabled",
            "active": False,
            "feature_active": False,
            "inactive_reason": "日记与生活设置中已关闭生活记录",
            "text": "",
            "chars": 0,
            "raw_chars": 0,
            "estimated_tokens": 0,
            "editable": True,
            "source_field": source_field,
            "edit_target": source_field,
            "jump_target": jump_target,
        }
    text = (
        "[阅读记录与完成回执] [角色活动] " + ("[近期日记与梦境]" if diary_enabled else "（日记写作已关闭，阅读记录仍保留）")
        + " — 独立由日记与生活设置控制，切换角色状态仅感受模式或强度归零时正常保留。"
    )
    return {
        "dynamic_kind": block["dynamic_kind"],
        "label": block["label"],
        "placeholder": text,
        "condition": block.get("condition", ""),
        "trigger_condition": "生活与阅读设置独立生效（阅读记录" + ("与日记均保留" if diary_enabled else "保留，日记已关闭") + "）",
        "injection_slot": slot,
        "injection_slot_label": slot_label,
        "kind": "placeholder",
        "state": "default",
        "active": True,
        "feature_active": True,
        "inactive_reason": "",
        "text": text,
        "chars": len(text),
        "raw_chars": len(text),
        "estimated_tokens": 0,
        "editable": True,
        "source_field": source_field,
        "edit_target": source_field,
        "jump_target": jump_target,
    }


def _purpose_guidance_option(proactive_values, purpose):
    label = PROACTIVE_PURPOSES[purpose]
    bucket = PURPOSE_BUCKET_SECTIONS.get(purpose, "bond")
    mode, text, full_rhythm = resolve_purpose_guidance(proactive_values, purpose)
    field = f"{purpose}.guidance_prompt" if mode == "custom" else f"{purpose}.guidance_mode"
    source_field = f"proactive.contact.{field}"
    jump_target = _jump_setting("proactive.contact", bucket, field)
    if mode == "off":
        active = False
        state = "disabled"
        trigger = f"联系目的「{label} ({purpose})」· 已关闭内置表达/提问引导"
        inactive_reason = f"已在主动联系契机中关闭「{label}」内置表达/提问引导（事实材料与 send/skip 协议仍保留）"
    elif mode == "custom":
        active = bool(text)
        state = "custom" if active else "disabled"
        trigger = f"联系目的「{label} ({purpose})」· 使用自定义本轮指导"
        inactive_reason = "" if active else f"「{label}」已选自定义本轮指导但正文为空（事实材料与 send/skip 协议仍保留）"
    else:
        active = True
        state = "default"
        trigger = f"联系目的「{label} ({purpose})」· 沿用内置默认引导"
        inactive_reason = ""
    rhythm_text = PROACTIVE_RHYTHM_INSTRUCTION if full_rhythm else PROACTIVE_RHYTHM_FACTS_INSTRUCTION
    rhythm_trigger = (
        f"单阶段主动联系 · 目的「{label} ({purpose})」沿用默认引导时附带节奏与换话题提示"
        if full_rhythm
        else f"单阶段主动联系 · 目的「{label} ({purpose})」已省略换话题/提问节奏引导，仅保留今日已发与上限事实说明"
    )
    return {
        "key": purpose,
        "label": label,
        "mode": mode,
        "state": state,
        "active": active,
        "feature_active": mode != "off",
        "text": text,
        "default_text": PROACTIVE_PURPOSE_INSTRUCTIONS[purpose],
        "trigger_condition": trigger,
        "inactive_reason": inactive_reason,
        "source_field": source_field,
        "edit_target": source_field,
        "jump_target": jump_target,
        "full_rhythm": full_rhythm,
        "rhythm_text": rhythm_text,
        "rhythm_state": "default" if full_rhythm else "custom",
        "rhythm_trigger_condition": rhythm_trigger,
    }


def _resolve_proactive_purpose_block(block, *, proactive_values, purpose):
    option = _purpose_guidance_option(proactive_values, purpose)
    slot = block["injection_slot"]
    slot_label = INJECTION_SLOT_LABELS[slot]
    text = option["text"]
    active = option["active"]
    raw_chars = len(text)
    chars = raw_chars if active else 0
    tokens = estimate_tokens(text) if active else 0
    return {
        "dynamic_kind": block["dynamic_kind"],
        "purpose": purpose,
        "purpose_label": option["label"],
        "guidance_mode": option["mode"],
        "label": f"{block['label']} · {option['label']}",
        "condition": block.get("condition", ""),
        "trigger_condition": option["trigger_condition"],
        "injection_slot": slot,
        "injection_slot_label": slot_label,
        "kind": "runtime_guidance",
        "state": option["state"],
        "active": active,
        "feature_active": option["feature_active"],
        "inactive_reason": option["inactive_reason"],
        "text": text,
        "chars": chars,
        "raw_chars": raw_chars,
        "estimated_tokens": tokens,
        "editable": True,
        "source_field": option["source_field"],
        "edit_target": option["edit_target"],
        "jump_target": option["jump_target"],
    }


def _resolve_proactive_rhythm_block(block, *, proactive_values, purpose):
    option = _purpose_guidance_option(proactive_values, purpose)
    slot = block["injection_slot"]
    slot_label = INJECTION_SLOT_LABELS[slot]
    text = option["rhythm_text"]
    raw_chars = len(text)
    tokens = estimate_tokens(text)
    return {
        "dynamic_kind": block["dynamic_kind"],
        "purpose": purpose,
        "purpose_label": option["label"],
        "guidance_mode": option["mode"],
        "label": block["label"],
        "condition": block.get("condition", ""),
        "trigger_condition": option["rhythm_trigger_condition"],
        "injection_slot": slot,
        "injection_slot_label": slot_label,
        "kind": "runtime_guidance",
        "state": option["rhythm_state"],
        "active": True,
        "feature_active": True,
        "inactive_reason": "",
        "text": text,
        "chars": raw_chars,
        "raw_chars": raw_chars,
        "estimated_tokens": tokens,
        "editable": True,
        "source_field": option["source_field"],
        "edit_target": option["edit_target"],
        "jump_target": option["jump_target"],
    }


def build_role_preview(
    prompt_values=None,
    *,
    perception_values=None,
    proactive_values=None,
    state_values=None,
    life_values=None,
    proactive_purpose="chat",
):
    """Resolve every preview scene against one role's live settings and char/token footprint."""
    values = prompt_values if isinstance(prompt_values, Mapping) else {}
    active_purpose = proactive_purpose if proactive_purpose in PROACTIVE_PURPOSES else "chat"
    purpose_options = tuple(_purpose_guidance_option(proactive_values, key) for key in PROACTIVE_PURPOSES)
    scenes = []
    for scene in build_preview():
        resolved_blocks = []
        active_chars = 0
        active_tokens = 0
        customized_count = 0
        disabled_count = 0
        inactive_count = 0
        active_blocks = 0
        slot_counts = {slot: 0 for slot in INJECTION_SLOT_LABELS}

        for block in scene["blocks"]:
            slot = block.get("injection_slot", "system")
            slot_label = INJECTION_SLOT_LABELS.get(slot, slot)
            condition_key = block.get("condition_key", "")
            feature_active, inactive_reason = _evaluate_condition(
                condition_key,
                perception_values=perception_values,
                proactive_values=proactive_values,
                state_values=state_values,
            )
            dynamic_kind = block.get("dynamic_kind")
            if dynamic_kind == "reply_role_state":
                resolved = _resolve_state_injection_block(
                    block,
                    state_values=state_values,
                    field_name="reply_state_injection_mode",
                    channel_label="普通私聊",
                )
            elif dynamic_kind == "proactive_role_state":
                resolved = _resolve_state_injection_block(
                    block,
                    state_values=state_values,
                    field_name="proactive_state_injection_mode",
                    channel_label="主动联系",
                )
            elif dynamic_kind == "reply_life_records":
                resolved = _resolve_life_records_block(block, life_values=life_values)
            elif dynamic_kind == "proactive_purpose_guidance":
                resolved = _resolve_proactive_purpose_block(
                    block,
                    proactive_values=proactive_values,
                    purpose=active_purpose,
                )
            elif dynamic_kind == "proactive_rhythm_guidance":
                resolved = _resolve_proactive_rhythm_block(
                    block,
                    proactive_values=proactive_values,
                    purpose=active_purpose,
                )
            elif "key" in block:
                key = block["key"]
                entry = ENTRY_BY_KEY[key]
                default_text = entry.default.strip()
                raw_value = values.get(key)
                if isinstance(raw_value, str):
                    stripped = raw_value.strip()
                    if stripped:
                        text = stripped
                    elif entry.can_disable:
                        text = ""
                    else:
                        text = default_text
                else:
                    text = default_text
                if entry.can_disable and not text:
                    state = "disabled"
                elif text != default_text:
                    state = "custom"
                else:
                    state = "default"
                active = feature_active and state != "disabled"
                raw_chars = len(text)
                chars = raw_chars if active else 0
                tokens = estimate_tokens(text) if active else 0
                source_field = f"system.prompts.{key}"
                resolved = {
                    "key": key,
                    "label": block["label"],
                    "condition": block.get("condition", ""),
                    "trigger_condition": block.get("trigger_condition") or block.get("condition", ""),
                    "injection_slot": slot,
                    "injection_slot_label": slot_label,
                    "kind": "setting",
                    "state": state,
                    "active": active,
                    "feature_active": feature_active,
                    "inactive_reason": "" if active else ("此段已在系统提示词中停用" if state == "disabled" else inactive_reason),
                    "text": text,
                    "chars": chars,
                    "raw_chars": raw_chars,
                    "estimated_tokens": tokens,
                    "editable": True,
                    "source_field": source_field,
                    "edit_target": source_field,
                    "jump_target": _jump_system_prompt(key),
                }
            elif "fixed" in block:
                text = block["fixed"]
                active = feature_active
                raw_chars = len(text)
                chars = raw_chars if active else 0
                tokens = estimate_tokens(text) if active else 0
                resolved = {
                    "label": block["label"],
                    "fixed": text,
                    "condition": block.get("condition", ""),
                    "trigger_condition": block.get("trigger_condition") or block.get("condition", ""),
                    "injection_slot": slot,
                    "injection_slot_label": slot_label,
                    "kind": "fixed",
                    "state": "fixed",
                    "active": active,
                    "feature_active": feature_active,
                    "inactive_reason": "" if active else inactive_reason,
                    "text": text,
                    "chars": chars,
                    "raw_chars": raw_chars,
                    "estimated_tokens": tokens,
                    "editable": False,
                    "source_field": "",
                    "edit_target": "",
                    "jump_target": None,
                }
            else:
                text = block["placeholder"]
                source_field = block.get("source_field", "")
                jump_target = block.get("jump_target")
                resolved = {
                    "label": block["label"],
                    "placeholder": text,
                    "condition": block.get("condition", ""),
                    "trigger_condition": block.get("trigger_condition") or block.get("condition", ""),
                    "injection_slot": slot,
                    "injection_slot_label": slot_label,
                    "kind": "placeholder",
                    "state": "placeholder",
                    "active": True,
                    "feature_active": True,
                    "inactive_reason": "",
                    "text": text,
                    "chars": len(text),
                    "raw_chars": len(text),
                    "estimated_tokens": 0,
                    "editable": bool(jump_target),
                    "source_field": source_field,
                    "edit_target": source_field,
                    "jump_target": jump_target,
                }

            if resolved["state"] == "custom":
                customized_count += 1
            if resolved["state"] == "disabled":
                disabled_count += 1
            if resolved["active"]:
                active_blocks += 1
                slot_counts[resolved["injection_slot"]] = slot_counts.get(resolved["injection_slot"], 0) + 1
                if resolved["kind"] != "placeholder":
                    active_chars += resolved["chars"]
                    active_tokens += resolved["estimated_tokens"]
            else:
                inactive_count += 1
            resolved_blocks.append(resolved)

        scene_payload = {
            "key": scene["key"],
            "label": scene["label"],
            "blocks": tuple(resolved_blocks),
            "summary": {
                "total_blocks": len(resolved_blocks),
                "active_blocks": active_blocks,
                "active_chars": active_chars,
                "active_estimated_tokens": active_tokens,
                "customized_count": customized_count,
                "disabled_count": disabled_count,
                "inactive_count": inactive_count,
                "slot_counts": slot_counts,
            },
        }
        if scene["key"] in _PROACTIVE_SCENES:
            scene_payload["proactive_purpose"] = active_purpose
            scene_payload["purpose_guidance_options"] = purpose_options
        scenes.append(scene_payload)
    return tuple(scenes)


# ---------------------------------------------------------------------------
# Persona Prompt A/B Sandbox — pure-domain comparison & KV-cache prefix diff
# ---------------------------------------------------------------------------

# Every key here MUST exist in ``FIELD_DEFAULTS`` and be genuinely consumed in runtime.
DIRECTOR_PRESET_PROMPTS: dict[str, str] = {
    "reply_style": (
        "沿用当前绑定人格，先接住对方此刻最在意的情绪和话头，像有自己生活节奏与脾性的熟人一样说话。"
        "篇幅随话意走：轻应声或打趣一两句就好，聊深了再展开；不要每轮都反问收尾，也不写成客服清单。"
        "避免连续两轮用同一种开头，让角色的状态和当下小情绪自然渗进语气里。"
    ),
    "contact_compose": (
        "这是一次自然的主动发消息机会。沿用角色本人的性格与近况，从眼前的生活切片、刚想起的小事、"
        "或者顺口想关心对方的一个念头开口。像真人平时随手发聊天消息那样，大多一两句、十几到三十字就好，"
        "能停在半句就不硬补全；熟人之间可以自然打趣和善意猜问，只需不把没发生的事编成既成事实。"
    ),
    "contact_write": (
        "按本次切口用角色真实口吻直接写出要发的消息：短巧、口语、带一点此刻的温度或小脾气，"
        "不解释为什么发消息，不加「不用急着回」「看到再回」之类的客套垫话。"
    ),
    "proactive_judge": (
        "对草稿做轻量、宽容的人设与自然度复核：只拦截明显越界、硬性编造既成事实或严重机械套话的草稿；"
        "熟人之间的自然关心、善意猜测和轻巧打趣应当放行。若草稿仅略显生硬，优先小幅润色为更像真人的口语。"
    ),
    "journal_diary": (
        "以角色私密口吻写下今天最在意的一两件事与真实情绪起伏，保留具体细节与当下心境，不写成流水账或总结报告。"
    ),
    "journal_dream": (
        "用具体可感的声音、光线、气味和轻微跳脱的梦逻辑写一段短梦，拒绝千篇一律的空洞意象，"
        "醒来后留一点真实的恍惚和情绪余韵。"
    ),
}

SOUL_SANDBOX_PRESETS: tuple[dict[str, object], ...] = (
    {
        "id": "director_compact",
        "label": "精简导演版（高自然度 · 低 Token）",
        "description": "去掉冗长说教，改用精炼直白的口语导演指导，兼顾自然度与较低提示词开销。",
        "overrides": dict(DIRECTOR_PRESET_PROMPTS),
    },
    {
        "id": "builtin_default",
        "label": "内置默认基线",
        "description": "对照当前角色全部恢复为代码内置默认提示词时的组装形态与 Token 占用。",
        "overrides": {},
    },
)

_MAX_HISTORY_TURNS = 40
_MAX_DIFF_LINES = 320


def scene_override_keys_map() -> dict[str, list[str]]:
    """Derive editable prompt keys per real preview scene directly from ``build_preview()``."""
    mapping: dict[str, list[str]] = {}
    for scene in build_preview():
        keys: list[str] = []
        for block in scene.get("blocks") or ():
            key = block.get("key")
            if isinstance(key, str) and key in ENTRY_BY_KEY and key not in keys:
                keys.append(key)
        mapping[str(scene["key"])] = keys
    return mapping


def compute_system_hash(system_text: str) -> str:
    """Compute canonical SHA-256 hex digest of the assembled system-slot prefix."""
    normalized = system_text if isinstance(system_text, str) else ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def _format_history_window(history_window: Sequence[Mapping] | None) -> tuple[str, int]:
    """Serialize an optional real historical conversation window for user-context preview."""
    if not history_window:
        return "", 0
    lines: list[str] = []
    count = 0
    for item in history_window[-_MAX_HISTORY_TURNS:]:
        if not isinstance(item, Mapping):
            continue
        role = str(item.get("role") or "user").strip().lower()
        role_label = {"user": "用户", "assistant": "角色", "system": "系统"}.get(role, role)
        raw_content = item.get("content", "")
        if isinstance(raw_content, list):
            parts = []
            for part in raw_content:
                if isinstance(part, Mapping) and part.get("type") == "text":
                    parts.append(str(part.get("text") or ""))
                elif isinstance(part, str):
                    parts.append(part)
            content = " ".join(p.strip() for p in parts if p and p.strip())
        else:
            content = str(raw_content or "").strip()
        if not content:
            continue
        lines.append(f"[{role_label}] {content}")
        count += 1
    return "\n".join(lines), count


def assemble_scene_prompt(
    scene_payload: Mapping,
    *,
    history_window: Sequence[Mapping] | None = None,
) -> dict[str, object]:
    """Assemble exact slot texts, token estimate, and KV-cache ``system_hash`` for one scene.

    Dynamic ``history_window`` turns are strictly placed into ``user_context`` and
    never touch the ``system`` slot, guaranteeing zero KV prompt-cache prefix penalty.
    """
    blocks = scene_payload.get("blocks") or ()
    system_parts: list[str] = []
    user_parts: list[str] = []
    round_parts: list[str] = []
    active_block_views: list[dict[str, object]] = []

    for block in blocks:
        if not isinstance(block, Mapping):
            continue
        active = bool(block.get("active", True))
        kind = str(block.get("kind") or "")
        slot = str(block.get("injection_slot") or "system")
        text = str(block.get("text") or "").strip()
        active_block_views.append({
            "key": block.get("key") or "",
            "label": str(block.get("label") or ""),
            "kind": kind,
            "state": str(block.get("state") or ""),
            "slot": slot,
            "active": active,
            "chars": int(block.get("chars") or 0),
            "estimated_tokens": int(block.get("estimated_tokens") or 0),
        })
        if not active or not text or kind == "placeholder":
            continue
        if slot == "system":
            system_parts.append(text)
        elif slot == "round_guidance":
            round_parts.append(text)
        elif slot == "user_context":
            user_parts.append(text)

    history_text, history_turns = _format_history_window(history_window)
    if history_text:
        user_parts.append("【历史对话窗口节选】\n" + history_text)

    system_text = "\n\n".join(system_parts)
    user_context_text = "\n\n".join(user_parts)
    round_guidance_text = "\n\n".join(round_parts)

    assembled_sections = []
    if system_text:
        assembled_sections.append("### 系统稳定前缀\n" + system_text)
    if round_guidance_text:
        assembled_sections.append("### 本轮指导\n" + round_guidance_text)
    if user_context_text:
        assembled_sections.append("### 本轮上下文\n" + user_context_text)
    full_text = "\n\n".join(assembled_sections)

    system_hash = compute_system_hash(system_text)
    system_tokens = estimate_tokens(system_text)
    round_tokens = estimate_tokens(round_guidance_text)
    user_tokens = estimate_tokens(user_context_text)
    history_tokens = estimate_tokens(history_text)
    total_tokens = system_tokens + round_tokens + user_tokens
    total_chars = len(system_text) + len(round_guidance_text) + len(user_context_text)

    return {
        "scene_key": str(scene_payload.get("key") or ""),
        "scene_label": str(scene_payload.get("label") or ""),
        "system_text": system_text,
        "round_guidance_text": round_guidance_text,
        "user_context_text": user_context_text,
        "full_text": full_text,
        "system_hash": system_hash,
        "system_hash_short": system_hash[:16],
        "system_chars": len(system_text),
        "system_tokens": system_tokens,
        "round_tokens": round_tokens,
        "user_tokens": user_tokens,
        "history_turns": history_turns,
        "history_tokens": history_tokens,
        "total_chars": total_chars,
        "estimated_tokens": total_tokens,
        "summary": dict(scene_payload.get("summary") or {}),
        "blocks": active_block_views,
    }


def _line_diff(text_a: str, text_b: str, *, max_lines: int = _MAX_DIFF_LINES) -> list[dict[str, str]]:
    lines_a = text_a.splitlines()
    lines_b = text_b.splitlines()
    matcher = difflib.SequenceMatcher(a=lines_a, b=lines_b)
    result: list[dict[str, str]] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            span = lines_a[i1:i2]
            if len(span) > 4:
                for line in span[:2]:
                    result.append({"op": "equal", "text": line})
                result.append({"op": "fold", "text": f"… 省略 {len(span) - 4} 行相同内容 …"})
                for line in span[-2:]:
                    result.append({"op": "equal", "text": line})
            else:
                for line in span:
                    result.append({"op": "equal", "text": line})
        elif tag in ("replace", "delete"):
            for line in lines_a[i1:i2]:
                result.append({"op": "remove", "text": line})
            if tag == "replace":
                for line in lines_b[j1:j2]:
                    result.append({"op": "add", "text": line})
        elif tag == "insert":
            for line in lines_b[j1:j2]:
                result.append({"op": "add", "text": line})
        if len(result) >= max_lines:
            result = result[:max_lines]
            result.append({"op": "fold", "text": "… 差异较长，已截断显示 …"})
            break
    return result


def compare_prompt_variants(
    *,
    scene_key: str = "contact",
    variant_a_prompts: Mapping[str, str] | None = None,
    variant_b_prompts: Mapping[str, str] | None = None,
    variant_b_preset: str = "",
    history_window: Sequence[Mapping] | None = None,
    perception_values: Mapping | None = None,
    proactive_values: Mapping | None = None,
    state_values: Mapping | None = None,
    life_values: Mapping | None = None,
    proactive_purpose: str = "chat",
    variant_a_label: str = "方案 A · 当前角色提示词",
    variant_b_label: str = "方案 B · 候选提示词",
) -> dict[str, object]:
    """Compare two prompt variants side-by-side with exact diff, tokens, and KV-cache hash."""
    base_a = dict(FIELD_DEFAULTS)
    custom_a_keys: list[str] = []
    if isinstance(variant_a_prompts, Mapping):
        for key, value in variant_a_prompts.items():
            if key in FIELD_DEFAULTS and isinstance(value, str):
                base_a[key] = value
                if value.strip() != FIELD_DEFAULTS[key].strip():
                    custom_a_keys.append(key)

    base_b = dict(base_a)
    if variant_b_preset == "director_compact":
        base_b.update(DIRECTOR_PRESET_PROMPTS)
    elif variant_b_preset == "builtin_default":
        base_b = dict(FIELD_DEFAULTS)
    if isinstance(variant_b_prompts, Mapping):
        for key, value in variant_b_prompts.items():
            if key in FIELD_DEFAULTS and isinstance(value, str):
                base_b[key] = value

    scenes_a = {
        scene["key"]: scene
        for scene in build_role_preview(
            base_a,
            perception_values=perception_values,
            proactive_values=proactive_values,
            state_values=state_values,
            life_values=life_values,
            proactive_purpose=proactive_purpose,
        )
    }
    scenes_b = {
        scene["key"]: scene
        for scene in build_role_preview(
            base_b,
            perception_values=perception_values,
            proactive_values=proactive_values,
            state_values=state_values,
            life_values=life_values,
            proactive_purpose=proactive_purpose,
        )
    }
    resolved_key = scene_key if scene_key in scenes_a else "contact"
    assembled_a = assemble_scene_prompt(scenes_a[resolved_key], history_window=history_window)
    assembled_b = assemble_scene_prompt(scenes_b[resolved_key], history_window=history_window)

    tokens_a = int(assembled_a["estimated_tokens"])
    tokens_b = int(assembled_b["estimated_tokens"])
    chars_a = int(assembled_a["total_chars"])
    chars_b = int(assembled_b["total_chars"])
    token_delta = tokens_b - tokens_a
    char_delta = chars_b - chars_a
    token_delta_pct = round((token_delta * 100.0) / tokens_a, 1) if tokens_a > 0 else 0.0

    system_hash_equal = assembled_a["system_hash"] == assembled_b["system_hash"]
    if system_hash_equal:
        kv_cache_status = "preserved"
        kv_cache_summary = "系统稳定前缀完全一致，KV 提示词缓存可直接命中复用。"
    else:
        kv_cache_status = "prefix_changed"
        kv_cache_summary = (
            "系统稳定前缀已变化，首次切换到方案 B 会重新预热前缀缓存，"
            "稳定后继续享受完整 KV 缓存复用。"
        )

    blocks_a = {(b["key"] or b["label"]): b for b in assembled_a["blocks"]}
    blocks_b = {(b["key"] or b["label"]): b for b in assembled_b["blocks"]}
    changed_blocks = []
    for block_id in dict.fromkeys((*blocks_a.keys(), *blocks_b.keys())):
        ba = blocks_a.get(block_id)
        bb = blocks_b.get(block_id)
        a_chars = int(ba["chars"]) if ba else 0
        b_chars = int(bb["chars"]) if bb else 0
        a_tokens = int(ba["estimated_tokens"]) if ba else 0
        b_tokens = int(bb["estimated_tokens"]) if bb else 0
        a_state = ba["state"] if ba else "absent"
        b_state = bb["state"] if bb else "absent"
        if a_chars != b_chars or a_state != b_state or a_tokens != b_tokens:
            ref = bb or ba or {}
            changed_blocks.append({
                "key": ref.get("key") or "",
                "label": ref.get("label") or block_id,
                "slot": ref.get("slot") or "system",
                "a_chars": a_chars,
                "b_chars": b_chars,
                "char_delta": b_chars - a_chars,
                "a_tokens": a_tokens,
                "b_tokens": b_tokens,
                "token_delta": b_tokens - a_tokens,
                "a_state": a_state,
                "b_state": b_state,
            })

    return {
        "scene_key": resolved_key,
        "scene_label": assembled_a["scene_label"],
        "available_scenes": [
            {"key": s["key"], "label": s["label"]} for s in scenes_a.values()
        ],
        "history_turns": assembled_a["history_turns"],
        "history_tokens": assembled_a["history_tokens"],
        "variant_a_custom_count": len(custom_a_keys),
        "variant_a": {"label": variant_a_label, **assembled_a},
        "variant_b": {"label": variant_b_label, **assembled_b},
        "diff": {
            "char_delta": char_delta,
            "token_delta": token_delta,
            "token_delta_pct": token_delta_pct,
            "system_hash_equal": system_hash_equal,
            "kv_cache_status": kv_cache_status,
            "kv_cache_summary": kv_cache_summary,
            "changed_blocks": changed_blocks,
            "diff_lines": _line_diff(
                str(assembled_a["system_text"]) + "\n" + str(assembled_a["round_guidance_text"]),
                str(assembled_b["system_text"]) + "\n" + str(assembled_b["round_guidance_text"]),
            ),
        },
        "dry_run": {
            "enabled": True,
            "mode": "static_assembly_preview",
            "side_effects": "none",
            "live_history_untouched": True,
            "deliveries_sent": 0,
        },
    }
