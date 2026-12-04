"""Role-resolved and static assembly previews for system prompt blocks."""

from __future__ import annotations

from companion_v2.conversation.private_reply_context import INSTRUCTION as PRIVATE_REPLY_INSTRUCTION
from companion_v2.role_work.state.cycle_prompts import MAINTENANCE as CYCLE_FORMAT

from . import background_rules as rules
from .catalog import ENTRY_BY_KEY


def _setting(key, condition="", *, condition_key=""):
    block = {"key": key, "label": ENTRY_BY_KEY[key].label, "condition": condition}
    if condition_key:
        block["condition_key"] = condition_key
    return block


def _fixed(label, text, condition="", *, condition_key=""):
    block = {"label": label, "fixed": text.strip(), "condition": condition}
    if condition_key:
        block["condition_key"] = condition_key
    return block


def _material(label, text, condition=""):
    return {"label": label, "placeholder": text, "condition": condition}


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
    """Static scene topology with runtime templates and material placeholders."""
    identity = _material("角色设定与任务提示", "[所选角色的人格] [模型任务提示]")
    contact_material = _material("当轮材料", "[联系由头] [时区与时间] [已授权的对话历史、回执和来源]")
    contact_options = _material("联系目的与来源说明", "[当前目的和来源的规则] [当轮可用能力]",
                                "随联系目的、来源和发送能力变化")
    contact_style = _material("主动表达与篇幅", "[主动表达模板] [篇幅与风格补充]", "由主动联系设置控制")
    contact_image = _setting("contact_image", "本轮生图可用")
    greetings = (
        _setting("contact_greeting", "日常问候机会", condition_key="daily_greeting"),
        _setting("contact_night_greeting", "夜间问候机会", condition_key="night_greeting"),
    )
    return (
        _scene("reply", "普通聊天",
            _material("宿主会话", "[AstrBot 人格] [宿主历史]"),
            _setting("reply_style"),
            _setting("reply_policy"),
            _fixed("私聊时序协议", PRIVATE_REPLY_INSTRUCTION),
            _setting("background"), _setting("memory", "私聊记忆可用"),
            _setting("relationship", "当前私聊相处资料可用"), _setting("knowledge", "角色知识可用"),
            _setting("reply_time_style", "感知中启用了当前时间", condition_key="current_time"),
            _material("私聊与感知材料", "[当前时间] [角色状态] [生活记录] [主动消息回执] [本轮原话]",
                      "取量由感知设置控制"),
            _setting("reply_cycle", "私聊材料含适用的周期时间线。默认附带当前阶段建议",
                     condition_key="state_cycle"),
            _setting("voice_rules", "本轮由模型编写语音标签"),
            _setting("voice_drama", "使用 Drama 3 朗读"),
            _setting("voice_s3_pro", "使用 S3 Pro 朗读"),
            _setting("voice_indextts", "使用 IndexTTS2 朗读")),
        _scene("contact", "主动联系 · 单阶段", identity,
            _setting("contact_compose"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_FORMAT), _setting("contact_continuity"),
            contact_style, contact_material, contact_options, contact_image, *greetings),
        _scene("contact-plan", "主动联系 · 规划", identity,
            _setting("contact_plan"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_PLAN_FORMAT), _setting("contact_continuity"),
            contact_material, contact_options),
        _scene("contact-write", "主动联系 · 写作", identity,
            _setting("contact_write"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_WRITE_FORMAT), contact_style, contact_material,
            _material("规划结果", "[本次切口、依据和需要避开的旧话题]", "规划决定发送时"),
            contact_options, contact_image, *greetings),
        _scene("proactive-judge", "主动联系 · 发送前自检", identity,
            _setting("proactive_judge", "开启主动发送前人格自检时", condition_key="proactive_judge"),
            _fixed("输出协议", rules.PROACTIVE_JUDGE_FORMAT, "开启主动发送前人格自检时",
                   condition_key="proactive_judge"),
            _setting("contact_continuity"),
            _material("草稿与核验材料", "[待检草稿] [联系由头与时区] [近期问答与已发消息] [角色状态]")),
        _scene("state", "状态维护", identity,
            _setting("state_maintenance"), _fixed("状态归属", rules.STATE_EVIDENCE),
            _fixed("输出协议", rules.STATE_MAINTENANCE_FORMAT),
            _fixed("周期输出协议", CYCLE_FORMAT, "周期模拟开启", condition_key="state_cycle"),
            _setting("state_cycle", "周期适用性符合时加入。默认模式也加入当前已识别阶段的建议",
                     condition_key="state_cycle"),
            _setting("state_expression", "至少一项已启用的状态配置填写了表达偏好",
                     condition_key="state_expression"),
            _material("关闭的项目与心情格式", "[当轮停用的模拟字段] [心情结构]", "随角色设置变化"),
            _setting("state_mood", "心情模拟开启", condition_key="state_mood"),
            _material("数值与任务条件", "[心情范围或保留数值] [技能说明] [对话干预说明]", "随本轮条件变化"),
            _material("本轮维护材料", "[当前时区与日程] [带原时间的历史状态] [当前阶段的配置偏好] [近期互动] [执行回执]")),
        _scene("diary", "日记", identity,
            _setting("journal_common"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _setting("journal_diary"), _fixed("输出协议", rules.JOURNAL_DIARY_FORMAT),
            _setting("journal_derivatives", "同轮提取日记摘要时"),
            _material("写作材料", "[目标日期] [入选素材] [近期日记] [角色写作偏好]")),
        _scene("dream", "梦境", identity,
            _setting("journal_common"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _setting("journal_dream"), _fixed("输出协议", rules.JOURNAL_DREAM_FORMAT),
            _setting("journal_derivatives", "同轮提取梦境摘要时"),
            _material("写作材料", "[目标日期] [入选素材] [近期梦境] [梦境题材和余韵设置]")),
        _scene("journal-derivatives", "日记与梦境 · 摘要", identity,
            _setting("journal_derivatives"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _fixed("输出协议", rules.JOURNAL_DERIVE_FORMAT), _material("原文", "[已保存的日记或梦境]")),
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


def build_role_preview(
    prompt_values=None,
    *,
    perception_values=None,
    proactive_values=None,
    state_values=None,
):
    """Resolve every preview scene against one role's live settings and char/token footprint."""
    values = prompt_values if isinstance(prompt_values, dict) else {}
    scenes = []
    for scene in build_preview():
        resolved_blocks = []
        active_chars = 0
        active_tokens = 0
        customized_count = 0
        disabled_count = 0
        inactive_count = 0
        active_blocks = 0

        for block in scene["blocks"]:
            condition_key = block.get("condition_key", "")
            feature_active, inactive_reason = _evaluate_condition(
                condition_key,
                perception_values=perception_values,
                proactive_values=proactive_values,
                state_values=state_values,
            )
            if "key" in block:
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
                resolved = {
                    "key": key,
                    "label": block["label"],
                    "condition": block.get("condition", ""),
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
                    "edit_target": f"system.prompts.{key}",
                }
                if state == "custom":
                    customized_count += 1
                if state == "disabled":
                    disabled_count += 1
                if active:
                    active_blocks += 1
                    active_chars += chars
                    active_tokens += tokens
                else:
                    inactive_count += 1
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
                    "edit_target": "",
                }
                if active:
                    active_blocks += 1
                    active_chars += chars
                    active_tokens += tokens
                else:
                    inactive_count += 1
            else:
                text = block["placeholder"]
                resolved = {
                    "label": block["label"],
                    "placeholder": text,
                    "condition": block.get("condition", ""),
                    "kind": "placeholder",
                    "state": "placeholder",
                    "active": True,
                    "feature_active": True,
                    "inactive_reason": "",
                    "text": text,
                    "chars": len(text),
                    "raw_chars": len(text),
                    "estimated_tokens": 0,
                    "editable": False,
                    "edit_target": "",
                }
                active_blocks += 1
            resolved_blocks.append(resolved)

        scenes.append({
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
            },
        })
    return tuple(scenes)
