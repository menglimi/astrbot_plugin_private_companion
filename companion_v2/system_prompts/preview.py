"""Static assembly previews using runtime templates and placeholders for live inputs."""

from companion_v2.role_work.state.cycle_prompts import MAINTENANCE as CYCLE_FORMAT

from . import background_rules as rules
from .catalog import ENTRY_BY_KEY


def _setting(key, condition=""):
    return {"key": key, "label": ENTRY_BY_KEY[key].label, "condition": condition}


def _fixed(label, text, condition=""):
    return {"label": label, "fixed": text.strip(), "condition": condition}


def _material(label, text, condition=""):
    return {"label": label, "placeholder": text, "condition": condition}


def _scene(key, label, *blocks):
    return {"key": key, "label": label, "blocks": blocks}


def build_preview():
    identity = _material("角色设定与任务提示", "[所选角色的人格] [模型任务提示]")
    contact_material = _material("当轮材料", "[联系由头] [时区与时间] [已授权的对话历史、回执和来源]")
    contact_options = _material("联系目的与来源说明", "[当前目的和来源的规则] [当轮可用能力]",
                                "随联系目的、来源和发送能力变化")
    contact_style = _material("主动表达与篇幅", "[主动表达模板] [篇幅与风格补充]", "由主动联系设置控制")
    greetings = (
        _setting("contact_greeting", "日常问候机会"),
        _setting("contact_night_greeting", "夜间问候机会"),
    )
    return (
        _scene("reply", "普通聊天",
            _material("宿主会话", "[AstrBot 人格] [宿主历史]"),
            _setting("reply_style"),
            _setting("background"), _setting("memory", "私聊记忆可用"),
            _setting("relationship", "当前私聊相处资料可用"), _setting("knowledge", "角色知识可用"),
            _setting("reply_time_style", "感知中启用了当前时间"),
            _material("私聊与感知材料", "[当前时间] [角色状态] [生活记录] [主动消息回执] [本轮原话]",
                      "取量由感知设置控制"),
            _setting("voice_rules", "本轮由模型编写语音标签"),
            _setting("voice_drama", "使用 Drama 3 朗读"), _setting("voice_indextts", "使用 IndexTTS2 朗读")),
        _scene("contact", "主动联系 · 单阶段", identity,
            _setting("contact_compose"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_FORMAT), _setting("contact_continuity"),
            contact_style, contact_material, contact_options, *greetings),
        _scene("contact-plan", "主动联系 · 规划", identity,
            _setting("contact_plan"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_PLAN_FORMAT), _setting("contact_continuity"),
            contact_material, contact_options),
        _scene("contact-write", "主动联系 · 写作", identity,
            _setting("contact_write"), _fixed("材料归属", rules.CONTACT_EVIDENCE),
            _fixed("输出协议", rules.CONTACT_WRITE_FORMAT), contact_style, contact_material,
            _material("规划结果", "[本次切口、依据和需要避开的旧话题]", "规划决定发送时"),
            contact_options, *greetings),
        _scene("state", "状态维护", identity,
            _setting("state_maintenance"), _fixed("状态归属", rules.STATE_EVIDENCE),
            _fixed("输出协议", rules.STATE_MAINTENANCE_FORMAT),
            _fixed("周期输出协议", CYCLE_FORMAT, "周期模拟开启"),
            _setting("state_cycle", "周期适用性符合时加入。默认模式也加入当前已识别阶段的建议"),
            _setting("state_expression", "至少一项已启用的状态配置填写了表达偏好"),
            _material("关闭的项目与心情格式", "[当轮停用的模拟字段] [心情结构]", "随角色设置变化"),
            _setting("state_mood", "心情模拟开启"),
            _material("数值与任务条件", "[心情范围或保留数值] [技能说明] [对话干预说明]", "随本轮条件变化"),
            _material("本轮维护材料", "[当前时区与日程] [带原时间的历史状态] [当前阶段的配置偏好] [近期互动] [执行回执]")),
        _scene("diary", "日记", identity,
            _setting("journal_common"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _setting("journal_diary"), _fixed("输出协议", rules.JOURNAL_DIARY_FORMAT),
            _material("写作材料", "[目标日期] [入选素材] [近期日记] [角色写作偏好]")),
        _scene("dream", "梦境", identity,
            _setting("journal_common"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _setting("journal_dream"), _fixed("输出协议", rules.JOURNAL_DREAM_FORMAT),
            _material("写作材料", "[目标日期] [入选素材] [近期梦境] [梦境题材和余韵设置]")),
        _scene("journal-derivatives", "日记与梦境 · 摘要", identity,
            _setting("journal_derivatives"), _fixed("素材归属", rules.JOURNAL_EVIDENCE),
            _fixed("输出协议", rules.JOURNAL_DERIVE_FORMAT), _material("原文", "[已保存的日记或梦境]")),
    )
