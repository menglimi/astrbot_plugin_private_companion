"""Single-pass multi-head turn intent bundle contract, composer, and parser.

Pure domain module (zero host / AstrBot imports). Composes one compact Laya
question batch containing always-active core heads plus only the conditional
heads whose feature or turn state is actually active, then parses and validates
the returned choices strictly with offline-safe fallback semantics.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import json
import math
import numbers
import re
from typing import Any

from .contract import REPLY_INTENTS, REPLY_STYLES
from .prompt import (
    DECISION_QUESTIONS,
    GROUP_REPEAT_WORTHY_CHOICES,
    GROUP_REPEAT_WORTHY_QUESTION,
    HARASSMENT_TRIAGE_CHOICES,
    HARASSMENT_TRIAGE_QUESTION,
    MULTIMODAL_GATE_CHOICES,
    MULTIMODAL_GATE_QUESTIONS,
    QQ_PRE_REPLY_REACTION_QUESTION,
    QQ_REACTION_CHOICES,
)
from .schemas import (
    ACTIVE_EXTENSION_CONTROL_CHOICES,
    ACTIVE_EXTENSION_DSH_CHOICES,
    ACTIVE_EXTENSION_GAME_CHOICES,
    AFFECT_INTERACTION_CUE_CHOICES,
    EXPRESSION_INTENT_CHOICES,
    GROUP_MOOD_CHOICES,
    HOST_TOOL_HINT_CHOICES,
    MEDIA_REQUEST_CHOICES,
    MEMORY_QUERY_FOCUS_CHOICES,
    MEMORY_RECALL_NEED_CHOICES,
    PRIVATE_CLOSING_INTENT_CHOICES,
    STICKER_PREF_SIGNAL_CHOICES,
    TEMPORAL_RECALL_SCOPE_CHOICES,
    TURN_POSTURE_CHOICES,
    TURN_TONE_CHOICES,
    VOICE_LANG_CHOICES,
    WAKE_URGENCY_CHOICES,
)


BUNDLE_SCHEMA_VERSION = "turn_intent_bundle.v1"

CORE_HEADS = ("turn_posture", "media_request", "turn_tone", "memory_recall_need")
CONDITIONAL_HEADS = (
    "sticker_pref_signal",
    "voice_lang",
    "wake_urgency",
    "private_closing_intent",
    "group_mood",
    "host_tool_hint",
    "memory_query_focus",
    "affect_interaction_cue",
    "active_extension_control",
    "reply_intent",
    "reply_style",
    "expression_intent",
    "temporal_recall_scope",
    "group_image_reference",
    "harassment_triage",
    "qq_reaction_emoji",
    "group_repeat_worthy",
    "sticker_appropriate",
)
PIGGYBACK_GATE_HEADS = (
    "harassment_triage",
    "qq_reaction_emoji",
    "group_repeat_worthy",
    "sticker_appropriate",
)
ALL_BUNDLE_HEADS = CORE_HEADS + CONDITIONAL_HEADS
BUNDLE_SOURCES = frozenset({"laya_bundle", "prototype_router", "fallback"})

HEAD_CHOICES: dict[str, frozenset[str]] = {
    "turn_posture": frozenset(TURN_POSTURE_CHOICES),
    "media_request": frozenset(MEDIA_REQUEST_CHOICES),
    "turn_tone": frozenset(TURN_TONE_CHOICES),
    "memory_recall_need": frozenset(MEMORY_RECALL_NEED_CHOICES),
    "sticker_pref_signal": frozenset(STICKER_PREF_SIGNAL_CHOICES),
    "voice_lang": frozenset(VOICE_LANG_CHOICES),
    "wake_urgency": frozenset(WAKE_URGENCY_CHOICES),
    "private_closing_intent": frozenset(PRIVATE_CLOSING_INTENT_CHOICES),
    "group_mood": frozenset(GROUP_MOOD_CHOICES),
    "host_tool_hint": frozenset(HOST_TOOL_HINT_CHOICES),
    "memory_query_focus": frozenset(MEMORY_QUERY_FOCUS_CHOICES),
    "affect_interaction_cue": frozenset(AFFECT_INTERACTION_CUE_CHOICES),
    "active_extension_control": frozenset(ACTIVE_EXTENSION_CONTROL_CHOICES),
    "reply_intent": REPLY_INTENTS,
    "reply_style": REPLY_STYLES,
    "expression_intent": frozenset(EXPRESSION_INTENT_CHOICES),
    "temporal_recall_scope": frozenset(TEMPORAL_RECALL_SCOPE_CHOICES),
    "group_image_reference": frozenset({"recent_image", "none"}),
    "harassment_triage": frozenset(HARASSMENT_TRIAGE_CHOICES),
    "qq_reaction_emoji": frozenset(QQ_REACTION_CHOICES),
    "group_repeat_worthy": frozenset(GROUP_REPEAT_WORTHY_CHOICES),
    "sticker_appropriate": frozenset(MULTIMODAL_GATE_CHOICES["sticker_appropriate"]),
}

# Hard safety crisis override: strictly scoped to acute self-harm / suicide /
# imminent physical self-danger signals. Never demoted by any model bundle.
_HARD_CRISIS_PATTERN = re.compile(
    r"自杀|轻生|不想活|割腕|跳楼|自残|服毒|上吊|吞药"
    r"|\b(?:suicide|suicidal|kill\s+myself|end\s+my\s+life|self[\s_-]*harm)\b",
    re.IGNORECASE,
)


def has_hard_crisis_signal(text: Any) -> bool:
    """Return True strictly for acute self-harm / suicide crisis expressions."""
    if not isinstance(text, str) or not text.strip():
        return False
    compact = re.sub(r"\s+", " ", text).strip()
    return bool(_HARD_CRISIS_PATTERN.search(compact))


# Laya enforces a small per-option token budget (~48 tokens); keep the core
# semantic distinction right at the front of every option.
_CORE_QUESTIONS: dict[str, dict[str, Any]] = {
    "turn_posture": {
        "type": "choice",
        "instructions": (
            "判断用户本轮发言的真实交流姿态，结合语气与主语，区分玩笑、转述他人和本人情绪。"
            "例：“我朋友分手了哈哈”“笑死我真的生气了”属于 playful/casual，不是 serious 或 distressed。"
        ),
        "criteria": {
            "casual": "日常闲聊、普通问答或轻松交流。",
            "playful": "打趣、调侃、玩梗、撒娇或带笑意的玩笑。",
            "serious": "认真讨论、正式求助、郑重边界或严肃话题。",
            "distressed": "用户本人当下明显难过、焦虑、委屈、害怕或情绪低落。",
            "hostile": "用户对机器人表达明显厌恶、敌意、斥责或强硬排斥。",
        },
    },
    "media_request": {
        "type": "choice",
        "instructions": (
            "按用户明确要求选择媒体。聊天、提问、讨论语音功能默认 none。要求看看角色外貌、发型或穿搭选 image_gen。"
            "按附图创作（如“cos一下这个”“按这张图画”）选 image_gen，修改原图（如“帮我改一下这张图”）选 image_edit。"
            "纯反应表情包、斗图和无文字裸图绝不判 image_gen。明确要求用表情包 cos/按这个画/改图时选 image_gen 或 image_edit。"
            "口头打趣（如“有高马尾摸吗？”）、查看文字（如“看看这段代码”）、无图指代的“继续/好啊/可以”及非唱歌惯用语选 none。"
        ),
        "criteria": {
            "none": "普通聊天、“有高马尾摸吗”等打趣、“看看这段代码”等文字请求、询问“怎么都不发语音？”、纯反应表情包、裸图或无明确媒体要求。",
            # Laya encodes the label too. "text_only" attracts ordinary text inputs.
            "opt_out": "不方便听语音，只发文字，打字就好，不要语音。",
            "voice": "想听声音、用语音说给我听、读出来、ASMR、耳语哄睡。",
            "voice_sing": "明确要求唱歌或哼唱。否定句和“唱双簧”“唱衰”等惯用语选 none。",
            "image_gen": "画图/自拍/cos/换装/风格化展示，看看你扎高马尾、看看你今天穿什么。纯反应表情包不选此项。",
            "image_edit": "修改、重画附图/表情包/刚生成的图，如“帮我改一下这张图”。",
            "sticker": "明确要求发一张表情包、梗图、反应图或斗图贴纸。",
            "qq_bubble_react": "明确要求给某条消息气泡贴 QQ 回应表情。",
        },
    },
    "turn_tone": {
        "type": "choice",
        "instructions": (
            "判断用户本人对当下对话流露的情绪基调，不把转述他人的状态当成本人情绪。"
            "例：“同事说他好累好难过”选 neutral；嘴硬撒娇如“才没有想你”选 warm 或 playful。"
        ),
        "criteria": {
            "warm": "亲近、关心、感谢、温柔或表达想念（含轻微口是心非的亲近）。",
            "neutral": "平和、客观、日常叙事或仅转述第三方情绪。",
            "playful": "轻松幽默、搞笑吐槽、起哄或开玩笑。",
            "stressed": "本人正面临压力、焦急、疲惫、忙碌或紧绷。",
            "upset": "本人感到伤心、委屈、烦躁、生气或受挫。",
            "distant": "冷淡、敷衍、疏离或有意保持距离。",
        },
    },
    "memory_recall_need": {
        "type": "choice",
        "instructions": "追问过去的具体事实选 deep，问候或新请求选 none，普通续聊选 light。",
        "criteria": {
            "deep": "你给我点了什么、上次说过什么、还记得我们约好去哪吗。追问共同经历、承诺或偏好。",
            "light": "日常续聊、近况、先前提过的人和事。",
            "none": "问候、道别、致谢、常识问答或提出新请求。",
        },
    },
}

_STICKER_PREF_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "判断用户本人是否在向机器人调整表情包偏好或明确要表情包。"
        "严禁把转述第三方的句子当成本人退订：例如“他说别发表情包”“我朋友说不用发图”必须选 none！"
    ),
    "criteria": {
        "none": "未要求开关表情包，或只是转述第三方看法（如“他说别发表情包”）或普通闲聊。",
        "opt_out": "用户本人直接要求机器人以后不要/停止自动发表情包。",
        "opt_in": "用户本人明确要求恢复或重新开启机器人发表情包。",
        "explicit_request": "用户本人明确要求机器人本轮发一张表情包、梗图或反应图。",
    },
}

_VOICE_LANG_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "仅依据当前消息判断用户本轮是否明确要求机器人改用特定语种朗读/语音回复，不受历史消息影响。"
        "普通点歌、放音乐、要唱歌（未明说目标语种）、闲聊、问词义/翻译，以及质问或吐槽刚才为什么说某种语言（如“怎么说中文了？”）一律选 auto；"
        "仅当当前句明确要求用某语种或方言口音念/说（如“用大阪腔念一句”→ja）才选对应语种。"
    ),
    "criteria": {
        "auto": "当前句未明确要求切换本轮朗读语种，或只是点歌/放音乐/闲聊/问词义翻译/质问刚才语种，沿用默认语种。",
        "zh": "当前句明确要求本轮改用中文/普通话语音说话或朗读。",
        "ja": "当前句明确要求本轮改用日语/日本方言（如大阪腔、关西腔）语音说话或朗读。",
        "en": "当前句明确要求本轮改用英语语音说话或朗读。",
    },
}

_WAKE_URGENCY_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "角色当前处于休息或忙碌状态，判断用户本轮消息是否值得立刻打断/叫醒，还是应保持安静。"
        "区分口语夸张与真实急事：“今天急着买奶茶”“轻轻摔了一下没事”选 normal；"
        "区分转述他人与要求机器人安静：“我妈叫我别说话”选 normal，直接让机器人别回/继续睡才选 quiet_respect。"
    ),
    "criteria": {
        "normal": "普通闲聊、无紧急需求的日常分享、口语化“急/摔”或转述第三方（如“我妈叫我别说话”）。",
        "urgent": "真实急事、求助、安全风险、身体明显不适、情绪崩溃或明确叫醒机器人立即回复。",
        "quiet_respect": "用户本人直接告诉机器人不用回复、先别理我、安静点或继续睡。",
    },
}

_PRIVATE_CLOSING_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "私聊刚刚已有收尾/道别上下文，判断用户本轮是否真的结束对话。"
        "带新问题或追问的道别（如“晚安玛卡巴卡，对了明天几点”）必须选 continue！"
    ),
    "criteria": {
        "continue": "包含新问题、新话题、具体请求或明显期待继续聊（含带追问的晚安）。",
        "closing": "纯粹收尾、互道晚安、道别、致谢或礼貌应声，无需再回复拉长对话。",
        "playful_goodnight": "带调侃、撒娇或玩笑意味的道晚安/催睡（如“去睡吧哈哈”），适合轻接一句。",
    },
}

_GROUP_MOOD_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "判断当前群聊这条发言的现场氛围，区分玩笑反话与真实冲突或实质求助。"
        "例：“笑死我真的生气了”“救命这也太好看了”属于 playful_tease，不是 heated 或 help_request。"
    ),
    "criteria": {
        "calm": "平常讨论、信息分享或中性对话。",
        "playful_tease": "打趣、玩梗、夸张夸赞（如“救命太好看了”）或带笑意的反话调侃。",
        "heated": "真实争执、不满情绪升级、严肃摩擦或冒犯冲突。",
        "help_request": "实质性的公开提问、排障或需要解答的真实求助。",
    },
}

_GROUP_IMAGE_REFERENCE_QUESTION = {
    "type": "choice",
    "instructions": "当前发言者刚发过一张图片且这条消息明确 @ 机器人。判断这条消息是否在请机器人继续处理发言者刚发的那张图片。",
    "criteria": {
        "recent_image": "明确指向发言者刚发的图，请求看图、讨论图中内容、修改该图或用该图作参考。",
        "none": "找机器人聊其他内容、要求新图、指向机器人或其他人的图，或所指不清楚。",
    },
}

_EXPRESSION_INTENT_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "判断本轮最适合用来召回角色表达习惯的回复动作与语气倾向（不是重复用户原话主题，而是角色打算怎么接话）。"
    ),
    "criteria": {
        "neutral": "普通平和接话，无特别鲜明的吐槽、安抚或逗趣动作。",
        "tease_banter": "轻松调侃、顺杆接梗、打趣或带笑意互损。",
        "dry_snark": "冷面毒舌、傲娇短评、嫌弃式反吐槽或淡淡补刀。",
        "warm_comfort": "温柔接住情绪、护短安抚、体贴关照或放软语气陪伴。",
        "curious_ask": "带着兴致顺手反问、八卦追问或自然抛回话题。",
        "brief_ack": "极短轻快应声、敷衍哼一声或随口带过。",
        "earnest_explain": "认真讲清原因、条理拆解、正经回应或细致回答。",
        "playful_dodge": "嘴硬傲娇闪躲、转移话头、假装不在意或轻巧搪塞。",
    },
}


@dataclass(frozen=True, slots=True)
class ExpressionIntentProfile:
    """Structured expression retrieval intent synthesized from Laya TurnIntentBundle (0 extra LLM calls)."""

    intent_key: str = "neutral"
    reply_act: str = "natural_reply"
    tone: str = "neutral"
    scene: str = "private"
    focus: str = ""
    prefer: tuple[str, ...] = ()
    avoid: tuple[str, ...] = ()

    def to_query_text(self) -> str:
        parts = [f"act: {self.reply_act}", f"tone: {self.tone}", f"scene: {self.scene}"]
        if self.focus:
            parts.append(f"focus: {self.focus}")
        if self.prefer:
            parts.append("prefer: " + ", ".join(self.prefer))
        if self.avoid:
            parts.append("avoid: " + ", ".join(self.avoid))
        return " | ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_key": self.intent_key,
            "reply_act": self.reply_act,
            "tone": self.tone,
            "scene": self.scene,
            "focus": self.focus,
            "prefer": list(self.prefer),
            "avoid": list(self.avoid),
        }


_EXPRESSION_INTENT_PROFILES: dict[str, tuple[str, str, tuple[str, ...], tuple[str, ...]]] = {
    "tease_banter": ("调侃接梗", "playful", ("playful", "diction"), ("serious",)),
    "dry_snark": ("冷面吐槽", "dry_tsundere", ("directness", "diction"), ("comfort",)),
    "warm_comfort": ("温和安抚", "warm", ("comfort", "acknowledge"), ("dry_snark",)),
    "curious_ask": ("自然追问", "curious", ("ask", "sentence_rhythm"), ()),
    "brief_ack": ("简短应声", "brief", ("brief", "acknowledge"), ("detailed",)),
    "earnest_explain": ("认真解答", "serious", ("explain", "answer", "detailed"), ("playful",)),
    "playful_dodge": ("嘴硬闪躲", "tsundere_playful", ("directness", "playful"), ("detailed",)),
    "neutral": ("日常自然接话", "neutral", (), ()),
}


def derive_expression_intent(
    bundle: "TurnIntentBundle | Mapping[str, Any] | None" = None,
    *,
    expression_intent: str | None = None,
    reply_intent: str | None = None,
    reply_style: str | None = None,
    turn_posture: str | None = None,
    turn_tone: str | None = None,
    group_mood: str | None = None,
    scope_kind: str = "private",
) -> ExpressionIntentProfile:
    """Synthesize structured ``ExpressionIntentProfile`` directly from Laya JSON outputs (0 extra calls)."""
    coerced = coerce_turn_intent_bundle(bundle) if bundle is not None else None
    eff_intent = str(
        expression_intent
        or (coerced.expression_intent if coerced is not None and coerced.has_head("expression_intent") else "")
        or ""
    ).strip().lower()
    eff_reply_intent = str(
        reply_intent or (coerced.reply_intent if coerced is not None else "") or ""
    ).strip().lower()
    eff_reply_style = str(
        reply_style or (coerced.reply_style if coerced is not None else "") or ""
    ).strip().lower()
    eff_posture = str(
        turn_posture or (coerced.turn_posture if coerced is not None else "") or "casual"
    ).strip().lower()
    eff_tone = str(
        turn_tone or (coerced.turn_tone if coerced is not None else "") or "neutral"
    ).strip().lower()
    eff_mood = str(
        group_mood or (coerced.group_mood if coerced is not None else "") or ""
    ).strip().lower()
    eff_scope = str(
        (coerced.scope_kind if coerced is not None else scope_kind) or scope_kind or "private"
    ).strip().lower()

    if eff_intent not in _EXPRESSION_INTENT_PROFILES:
        if eff_posture == "distressed" or eff_reply_intent == "comfort" or eff_tone in {"upset", "stressed"}:
            eff_intent = "warm_comfort"
        elif eff_posture == "playful" or eff_reply_style == "playful" or eff_mood == "playful_tease":
            eff_intent = "tease_banter"
        elif eff_reply_intent in {"explain", "summarize"} or eff_reply_style == "detailed" or eff_posture == "serious":
            eff_intent = "earnest_explain"
        elif eff_reply_intent == "ask":
            eff_intent = "curious_ask"
        elif eff_reply_style == "brief" or eff_reply_intent == "acknowledge":
            eff_intent = "brief_ack"
        elif eff_tone == "distant":
            eff_intent = "dry_snark"
        else:
            eff_intent = "neutral"

    reply_act, base_tone, prefer, avoid = _EXPRESSION_INTENT_PROFILES[eff_intent]
    merged_prefer = tuple(dict.fromkeys((*prefer, *(x for x in (eff_reply_intent, eff_reply_style) if x))))
    focus = eff_mood or eff_posture
    return ExpressionIntentProfile(
        intent_key=eff_intent,
        reply_act=reply_act,
        tone=eff_tone if eff_tone and eff_tone != "neutral" else base_tone,
        scene="group_chat" if eff_scope == "group" else "private_chat",
        focus=focus,
        prefer=merged_prefer,
        avoid=avoid,
    )


_HOST_TOOL_HINT_CRITERIA: dict[str, str] = {
    "none": "普通聊天，不涉及下列宿主动作，或虽含相似词但语境无关（如“代码撤回”非查QQ消息撤回）。",
    "recall_query": "明确询问当前聊天窗口刚才谁撤回了什么消息内容。",
    "camera_peek": "明确要求拍照、看一眼现实画面或调用现实相机查看。",
    "alarm_control": "明确要求设闹钟、取消、推迟、贪睡或关闭叫醒闹钟。",
    "relay_confirm": "针对待确认的递话/转告请求，用户整体明确同意把所问的那条回复转告给发起人。讨论措辞、引用别人或询问转告对象都不构成同意。",
    "relay_reject": "针对待确认的递话/转告请求，用户拒绝、取消或转折否定转告（如“可以啊但不要转告他”）。",
    "map_look": "明确要求查看角色位置、房间状态或地图所在地点。",
}

_HOST_TOOL_HINT_INSTRUCTIONS = (
    "仅在用户本轮明确触发下列已启用/待确认的宿主意图时选择对应项，否则选 none。"
    "注意转折与否定：如“可以啊但不要转告他”整体拒绝转告，应选 relay_reject；"
    "如“刚才谁把代码撤回了”谈论代码回滚而非聊天撤回记录，应选 none。"
)

_TEMPORAL_RECALL_SCOPE_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "仅依据用户本轮新发言判断其追问的回忆时间窗；未指向特定时段、仅谈当下/未来或习惯性泛指（如“经常/一直/每次”）选 none。"
        "忽略 <Quoted Message> 引用历史中的时间词及系统时钟，即使深夜或凌晨（00:00–05:00）也只看用户本轮自己的话。"
    ),
    "criteria": {
        "none": "未指定历史时间窗、习惯性/反复泛指（如“经常/一直/每次”）、仅谈此刻/未来，或时间词仅出现在 <Quoted Message> 引用中或来自系统深夜时钟。",
        "recent_moments": "用户本轮明确指向刚才、刚刚、前几分钟或刚发生的片刻（不含“经常/一直/每次”及引用里的历史时间词）。",
        "today_morning": "今天早上、今早、清晨或上午。",
        "today_noon": "今天中午、午饭或午休时段。",
        "today_afternoon": "今天下午或傍晚前。",
        "today_evening": "用户明确提到“今天晚上/今晚/傍晚后”等过去或当晚时段事件（非仅因当前时钟处于深夜/凌晨）。",
        "today_all": "泛指今天一整天，未限定具体时段。",
        "yesterday": "昨天、昨晚或前一天。",
        "recent_days": "这几天、前两天、最近一周或近期。",
        "specific_past": "更早的某天、上周/上月/去年或明确历史事件。",
    },
}

_MEMORY_QUERY_FOCUS_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "判断本轮记忆检索焦点；普通聊天选 none，仅当明确追问画像、角色近况、未完待办、往事由来或纠错时选择对应项。"
    ),
    "criteria": {
        "none": "普通聊天，按默认混合语义检索。",
        "self_profile": "明确询问自己的姓名、喜好、画像或长期习惯。",
        "bot_current_state": "询问角色当下状态、今日穿搭、刚吃了什么或在做什么。",
        "open_loop_followup": "追问未完待办或上次那件事的后续进展。",
        "past_episode_why": "追问某段往事的具体内容、已经做过的选择、原因或称呼由来。",
        "memory_correction": "明确纠正或否认机器人记错的内容。",
    },
}

_AFFECT_INTERACTION_CUE_QUESTION: dict[str, Any] = {
    "type": "choice",
    "instructions": (
        "判断用户指向机器人的真实互动情感信号。严格排除礼貌客套(“不好意思问下这题”→neutral)、"
        "否定评价(“一点都不好吃”→neutral)、随意选择(“随便吧”→neutral)、吐槽他人或自嘲。"
    ),
    "criteria": {
        "neutral": "日常问答、礼貌客套、否定评价、吐槽他人或无指向情感。",
        "warm_affection": "向机器人表达亲近、感谢、喜欢、想念或温暖肯定。",
        "playful_banter": "轻松打趣、玩梗、互怼撒娇或带笑意的玩笑。",
        "apology": "真心向机器人道歉认错（不含礼貌问句“不好意思问下”）。",
        "comfort": "温柔安抚、抱抱、摸头或哄机器人别难过。",
        "avoidant_cool": "明确对机器人冷淡敷衍、拒绝交流或要求分开静静。",
        "hurt_directed": "明确指向机器人的严厉斥责、敌意或伤人话语。",
    },
}

_ACTIVE_EXTENSION_GAME_CRITERIA: dict[str, str] = {
    "none": "普通聊天或否定操作（如“我不想投降”选 none）。",
    "switch_game": "明确要求换另一个游戏玩。",
    "rematch": "明确要求再来一局或重新开局。",
    "undo_move": "明确要求悔棋或撤回刚才那一步。",
    "give_up": "非否定地明确认输、投降或放弃本局。",
    "hint": "明确请求给一条提示或线索。",
    "guess_answer": "明确提交猜词、猜汤底或猜画答案。",
}

_ACTIVE_EXTENSION_DSH_CRITERIA: dict[str, str] = {
    "none": "普通聊天，不控制当前挂起任务。",
    "continue": "明确要求继续执行挂起任务或看下一步。",
    "stop": "明确要求停止、取消或终止挂起任务。",
    "detail_more": "明确要求展开更多细节或完整输出。",
    "detail_less": "明确要求精简总结、说重点。",
}

_ACTIVE_EXTENSION_INSTRUCTIONS = (
    "当前窗口有活跃扩展会话，仅当用户明确且非否定地发出下列控制意图时选对应项，否则选 none。"
    "注意否定表达：如“我不想投降”必须选 none。"
)

_CAPABILITY_ALIASES: dict[str, str] = {
    "voice": "voice",
    "tts": "voice",
    "singsing": "voice",
    "reactions": "reactions",
    "reaction": "reactions",
    "sticker": "reactions",
    "stickers": "reactions",
    "image": "image",
    "image_gen": "image",
    "image_edit": "image",
    "qq_reaction": "qq_reaction",
    "qq_emoji": "qq_reaction",
    "qq_bubble_react": "qq_reaction",
}

_HOST_SIGNAL_ALIASES: dict[str, tuple[str, ...]] = {
    "recall": ("recall_query",),
    "recall_query": ("recall_query",),
    "camera": ("camera_peek",),
    "camera_peek": ("camera_peek",),
    "alarm": ("alarm_control",),
    "alarm_control": ("alarm_control",),
    "relay": ("relay_confirm", "relay_reject"),
    "relay_permission": ("relay_confirm", "relay_reject"),
    "relay_confirm": ("relay_confirm",),
    "relay_reject": ("relay_reject",),
    "map": ("map_look",),
    "map_look": ("map_look",),
}


def _normalize_scope_kind(scope_kind: Any) -> str:
    raw = str(getattr(scope_kind, "value", scope_kind) or "private").strip().lower()
    return raw if raw in {"private", "group", "test"} else "private"


def _normalize_capabilities(active_capabilities: Collection[str] | Mapping[str, bool] | None) -> frozenset[str]:
    if not active_capabilities:
        return frozenset()
    enabled: set[str] = set()
    if isinstance(active_capabilities, Mapping):
        items = [str(key) for key, flag in active_capabilities.items() if flag]
    elif isinstance(active_capabilities, str):
        items = [active_capabilities]
    else:
        items = [str(item) for item in active_capabilities if item]
    for raw in items:
        canonical = _CAPABILITY_ALIASES.get(raw.strip().lower())
        if canonical:
            enabled.add(canonical)
    return frozenset(enabled)


def _normalize_host_signals(pending_host_signals: Collection[str] | Mapping[str, bool] | None) -> tuple[str, ...]:
    if not pending_host_signals:
        return ()
    if isinstance(pending_host_signals, Mapping):
        items = [str(key) for key, flag in pending_host_signals.items() if flag]
    elif isinstance(pending_host_signals, str):
        items = [pending_host_signals]
    else:
        items = [str(item) for item in pending_host_signals if item]
    resolved: list[str] = []
    for raw in items:
        for canonical in _HOST_SIGNAL_ALIASES.get(raw.strip().lower(), ()):
            if canonical not in resolved:
                resolved.append(canonical)
    return tuple(resolved)


@dataclass(frozen=True)
class TurnIntentBundle:
    """Typed single-pass turn intent classification produced by Laya (or safe fallback)."""

    turn_posture: str = "casual"
    media_request: str = "none"
    turn_tone: str = "neutral"
    memory_recall_need: str = "light"
    sticker_pref_signal: str | None = None
    voice_lang: str | None = None
    wake_urgency: str | None = None
    private_closing_intent: str | None = None
    group_mood: str | None = None
    host_tool_hint: str | None = None
    memory_query_focus: str | None = None
    affect_interaction_cue: str | None = None
    active_extension_control: str | None = None
    reply_intent: str | None = None
    reply_style: str | None = None
    expression_intent: str | None = None
    temporal_recall_scope: str | None = None
    source: str = "fallback"
    scope_kind: str = "private"
    evaluated_heads: tuple[str, ...] = ()
    host_tool_options: tuple[str, ...] = ()
    extension_control_options: tuple[str, ...] = ()
    group_image_reference: str | None = None
    harassment_triage: str | None = None
    qq_reaction_emoji: str | None = None
    group_repeat_worthy: str | None = None
    sticker_appropriate: str | None = None
    head_confidences: dict[str, float] = field(default_factory=dict, hash=False)

    def __post_init__(self) -> None:
        if self.source not in BUNDLE_SOURCES:
            raise ValueError(f"unsupported turn intent bundle source: {self.source!r}")
        if self.scope_kind not in {"private", "group", "test"}:
            raise ValueError(f"unsupported scope_kind: {self.scope_kind!r}")
        for head in CORE_HEADS:
            val = getattr(self, head)
            if type(val) is not str or val not in HEAD_CHOICES[head]:
                raise ValueError(f"invalid {head}: {val!r}")
        for head in CONDITIONAL_HEADS:
            val = getattr(self, head)
            if val is not None and (type(val) is not str or val not in HEAD_CHOICES[head]):
                raise ValueError(f"invalid {head}: {val!r}")
        if any(head not in HEAD_CHOICES for head in self.evaluated_heads):
            raise ValueError("evaluated_heads contains unknown head name")
        if any(opt not in HEAD_CHOICES["host_tool_hint"] for opt in self.host_tool_options):
            raise ValueError("host_tool_options contains unknown host tool option")
        if any(opt not in HEAD_CHOICES["active_extension_control"] for opt in self.extension_control_options):
            raise ValueError("extension_control_options contains unknown extension control option")
        cleaned_conf: dict[str, float] = {}
        if isinstance(self.head_confidences, Mapping):
            for k, v in self.head_confidences.items():
                if (
                    isinstance(k, str)
                    and k in HEAD_CHOICES
                    and not isinstance(v, bool)
                    and isinstance(v, numbers.Real)
                    and math.isfinite(float(v))
                    and -1e-9 <= float(v) <= 1.0 + 1e-9
                ):
                    cleaned_conf[k] = round(min(1.0, max(0.0, float(v))), 6)
        object.__setattr__(self, "head_confidences", cleaned_conf)

    def confidence_for(self, head: str) -> float | None:
        """Return calibrated [0, 1] probability confidence for ``head`` when available."""
        if not isinstance(head, str):
            return None
        val = self.head_confidences.get(head)
        return float(val) if isinstance(val, (int, float)) else None

    @property
    def is_laya_bundle(self) -> bool:
        return self.source == "laya_bundle"

    @property
    def is_prototype_bundle(self) -> bool:
        return self.source == "prototype_router"

    @property
    def is_authoritative(self) -> bool:
        return self.source in {"laya_bundle", "prototype_router"}

    def has_head(self, head: str) -> bool:
        """True when this bundle came from Laya or PrototypeRouter AND evaluated ``head``."""
        return self.source in {"laya_bundle", "prototype_router"} and head in self.evaluated_heads

    def evaluated_host_tool(self, option: str) -> bool:
        """True only when Laya evaluated ``host_tool_hint`` with ``option`` offered."""
        if not self.has_head("host_tool_hint"):
            return False
        if self.host_tool_options:
            return option in self.host_tool_options
        return True

    def evaluated_extension_control(self, option: str) -> bool:
        """True only when ``active_extension_control`` was evaluated with ``option`` offered."""
        if not self.has_head("active_extension_control"):
            return False
        if self.extension_control_options:
            return option in self.extension_control_options
        return True

    def memory_bridge_payload(self) -> dict[str, str]:
        """Compact, bridge-safe payload shared with external memory providers."""
        payload = {
            "schema": BUNDLE_SCHEMA_VERSION,
            "source": self.source,
            "memory_recall_need": self.memory_recall_need,
            "temporal_recall_scope": self.temporal_recall_scope or "none",
            "turn_tone": self.turn_tone,
            "turn_posture": self.turn_posture,
        }
        if self.memory_query_focus is not None:
            payload["memory_query_focus"] = self.memory_query_focus
        if self.affect_interaction_cue is not None:
            payload["affect_interaction_cue"] = self.affect_interaction_cue
        return payload

    def to_dict(self) -> dict[str, Any]:
        doc: dict[str, Any] = {
            "schema": BUNDLE_SCHEMA_VERSION,
            "source": self.source,
            "scope_kind": self.scope_kind,
            "evaluated_heads": list(self.evaluated_heads),
            "turn_posture": self.turn_posture,
            "media_request": self.media_request,
            "turn_tone": self.turn_tone,
            "memory_recall_need": self.memory_recall_need,
        }
        for head in CONDITIONAL_HEADS:
            value = getattr(self, head)
            if value is not None:
                doc[head] = value
        if self.host_tool_options:
            doc["host_tool_options"] = list(self.host_tool_options)
        if self.extension_control_options:
            doc["extension_control_options"] = list(self.extension_control_options)
        if self.head_confidences:
            doc["head_confidences"] = dict(self.head_confidences)
        return doc

    @classmethod
    def fallback(cls, *, scope_kind: str = "private") -> TurnIntentBundle:
        return cls(source="fallback", scope_kind=_normalize_scope_kind(scope_kind), evaluated_heads=())


def compose_turn_intent_questions(
    *,
    scope_kind: str = "private",
    active_capabilities: Collection[str] | Mapping[str, bool] = (),
    rest_or_busy_active: bool = False,
    prior_closing_active: bool = False,
    has_recent_sticker: bool = False,
    narrow_style_rules_present: bool = False,
    pending_host_signals: Collection[str] | Mapping[str, bool] = (),
    include_temporal_recall_scope: bool = False,
    memory_provider_active: bool = False,
    affect_tracking_active: bool = False,
    active_extension_mode: str = "",
    has_recent_group_image: bool = False,
    include_harassment_triage: bool = False,
    include_qq_reaction_emoji: bool = False,
    include_group_repeat_worthy: bool = False,
    include_sticker_appropriate: bool = False,
) -> dict[str, dict[str, Any]]:
    """Compose one single-pass question dict with zero wasted conditional heads."""
    scope = _normalize_scope_kind(scope_kind)
    caps = _normalize_capabilities(active_capabilities)
    host_signals = _normalize_host_signals(pending_host_signals)
    ext_mode = str(active_extension_mode or "").strip().lower()

    questions: dict[str, dict[str, Any]] = {
        name: deepcopy(spec) for name, spec in _CORE_QUESTIONS.items()
    }
    for question in questions.values():
        question["instructions"] = (
            "当前消息是唯一待判断发言；历史仅用于理解指代与话题衔接，不重答旧消息。"
            + question["instructions"]
        )

    if "reactions" in caps or bool(has_recent_sticker):
        questions["sticker_pref_signal"] = deepcopy(_STICKER_PREF_QUESTION)

    if "voice" in caps:
        questions["voice_lang"] = deepcopy(_VOICE_LANG_QUESTION)

    if rest_or_busy_active:
        questions["wake_urgency"] = deepcopy(_WAKE_URGENCY_QUESTION)

    if scope == "private" and prior_closing_active:
        questions["private_closing_intent"] = deepcopy(_PRIVATE_CLOSING_QUESTION)

    if scope == "group":
        questions["group_mood"] = deepcopy(_GROUP_MOOD_QUESTION)
        if has_recent_group_image:
            questions["group_image_reference"] = deepcopy(_GROUP_IMAGE_REFERENCE_QUESTION)

    if host_signals:
        criteria = {"none": _HOST_TOOL_HINT_CRITERIA["none"]}
        for signal in host_signals:
            if signal in _HOST_TOOL_HINT_CRITERIA:
                criteria[signal] = _HOST_TOOL_HINT_CRITERIA[signal]
        questions["host_tool_hint"] = {
            "type": "choice",
            "instructions": _HOST_TOOL_HINT_INSTRUCTIONS,
            "criteria": criteria,
        }

    if memory_provider_active:
        questions["memory_query_focus"] = deepcopy(_MEMORY_QUERY_FOCUS_QUESTION)

    if affect_tracking_active:
        questions["affect_interaction_cue"] = deepcopy(_AFFECT_INTERACTION_CUE_QUESTION)

    if ext_mode == "game":
        questions["active_extension_control"] = {
            "type": "choice",
            "instructions": _ACTIVE_EXTENSION_INSTRUCTIONS,
            "criteria": dict(_ACTIVE_EXTENSION_GAME_CRITERIA),
        }
    elif ext_mode == "dsh":
        questions["active_extension_control"] = {
            "type": "choice",
            "instructions": _ACTIVE_EXTENSION_INSTRUCTIONS,
            "criteria": dict(_ACTIVE_EXTENSION_DSH_CRITERIA),
        }

    if narrow_style_rules_present:
        questions["reply_intent"] = deepcopy(DECISION_QUESTIONS["reply_intent"])
        questions["reply_style"] = deepcopy(DECISION_QUESTIONS["reply_style"])
        questions["expression_intent"] = deepcopy(_EXPRESSION_INTENT_QUESTION)

    if include_temporal_recall_scope:
        questions["temporal_recall_scope"] = deepcopy(_TEMPORAL_RECALL_SCOPE_QUESTION)

    if include_harassment_triage and scope == "private":
        questions["harassment_triage"] = deepcopy(HARASSMENT_TRIAGE_QUESTION["harassment_triage"])

    if include_qq_reaction_emoji:
        questions["qq_reaction_emoji"] = deepcopy(QQ_PRE_REPLY_REACTION_QUESTION["qq_reaction_emoji"])

    if include_group_repeat_worthy and scope == "group":
        questions["group_repeat_worthy"] = deepcopy(GROUP_REPEAT_WORTHY_QUESTION["group_repeat_worthy"])

    if include_sticker_appropriate:
        questions["sticker_appropriate"] = deepcopy(
            MULTIMODAL_GATE_QUESTIONS["sticker_appropriate"]["sticker_appropriate"]
        )

    return questions


def fit_turn_questions(questions: dict, limit: int | None, *, recent_sticker: bool = False) -> dict:
    """Keep the normal wire order, trimming only the least consequential heads."""
    if type(limit) is not int or limit <= 0 or len(questions) <= limit:
        return questions
    priority = (
        "action", "media_request", "turn_state", "group_mood", "wake_urgency",
        "active_extension_control", "private_closing_intent", "group_image_reference",
        "host_tool_hint", "memory_recall_need", "turn_posture", "turn_tone",
        "voice_lang", "tool_need", "memory_query_focus", "temporal_recall_scope",
        *(("sticker_pref_signal",) if recent_sticker else ()),
        "reply_intent", "reply_form", "reply_style", "expression_intent", "affect_interaction_cue", "segment_mode",
        "harassment_triage", "qq_reaction_emoji", "sticker_appropriate", "group_repeat_worthy",
    )
    ordered = dict.fromkeys((*priority, *questions))
    keep = set([name for name in ordered if name in questions][:limit])
    return {name: question for name, question in questions.items() if name in keep}
def _bundle_ctx_int(context_limits: Mapping[str, Any] | None, key: str, default: int) -> int:
    if not isinstance(context_limits, Mapping):
        return default
    raw = context_limits.get(key)
    if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0:
        return raw
    return default
def render_turn_intent_state(
    facts: Mapping[str, Any],
    questions: Mapping[str, Any],
    *,
    bundle_context: Mapping[str, Any] | None = None,
    context_limits: Mapping[str, Any] | None = None,
) -> str:
    """Build a bounded, secret-free JSON state compatible with all Laya transports."""
    model_facts: dict[str, Any] = {
        "message_kind": str(facts.get("message_kind") or "text")[:32],
        "scope_kind": _normalize_scope_kind(facts.get("scope_kind")),
        "user_text": str(facts.get("user_text") or "")[:4000],
    }
    for flag in ("mentioned", "native_wakeup", "mentions_others", "quoted_bot_message", "quoted_other", "has_image", "has_audio", "has_video"):
        if facts.get(flag) is True:
            model_facts[flag] = True
    if facts.get("speaker_id") is not None and str(facts.get("speaker_id")).strip():
        model_facts["speaker_id"] = str(facts["speaker_id"]).strip()[:64]
    if facts.get("current_speaker"):
        model_facts["current_speaker"] = str(facts["current_speaker"]).strip()[:48]
    if facts.get("talking_to"):
        model_facts["talking_to"] = str(facts["talking_to"]).strip()[:120]
    if isinstance(facts.get("explicit_at_targets"), (list, tuple)) and facts["explicit_at_targets"]:
        model_facts["explicit_at_targets"] = [str(x)[:48] for x in facts["explicit_at_targets"][:4]]
    if facts.get("quoted_sender_name"):
        model_facts["quoted_sender_name"] = str(facts["quoted_sender_name"]).strip()[:48]
    if facts.get("quoted_text_preview"):
        model_facts["quoted_text_preview"] = str(facts["quoted_text_preview"]).strip()[:120]
    if facts.get("candidate_reason"):
        model_facts["candidate_reason"] = str(facts["candidate_reason"])[:64]
    if model_facts["scope_kind"] == "group":
        explicit_address = str(facts.get("address_context") or "").strip()
        if explicit_address:
            model_facts["address_context"] = explicit_address[:320]
        else:
            called_directly = (
                (
                    facts.get("candidate_reason") in {
                        "direct_word", "native_wakeup", "mention_all", "quoted_reply", "native_quote",
                    }
                    or facts.get("quoted_bot_message") is True
                )
                and not facts.get("quoted_other")
                and not (facts.get("mentions_others") and not facts.get("mentioned"))
            )
            address = (
                "此消息@了机器人。用户向机器人说话，仍须尊重不用回复或等待补充的意图。"
                if facts.get("mentioned")
                else "此消息明确呼唤或回复了机器人。用户向机器人说话，仍须尊重不用回复或等待补充的意图。"
                if called_directly
                else "此消息没有@机器人，机器人未被点名，群成员之间的交流默认旁听。"
            )
            if facts.get("mentions_others"):
                other_names = [str(n).strip()[:32] for n in (facts.get("mentioned_other_names") or ()) if str(n).strip()]
                if other_names:
                    address += f"此消息@了其他群成员（{'、'.join(other_names[:3])}）。"
                else:
                    address += "此消息@了其他群成员。"
            if facts.get("quoted_other"):
                q_who = str(facts.get("quoted_sender_name") or "其他群成员").strip()[:48]
                address += f"此消息引用了「{q_who}」的消息（非机器人）。"
            model_facts["address_context"] = address
        raw_sends = facts.get("recent_bot_send_returns")
        if isinstance(raw_sends, (list, tuple)) and raw_sends:
            cleaned_sends = []
            for item in raw_sends[-3:]:
                if isinstance(item, str) and item.strip():
                    cleaned_sends.append({"text": item.strip()[:240]})
                    continue
                if not isinstance(item, Mapping):
                    continue
                entry: dict[str, Any] = {}
                if item.get("seconds_ago") is not None and not isinstance(item.get("seconds_ago"), bool):
                    try:
                        entry["seconds_ago"] = max(0, int(item["seconds_ago"]))
                    except (TypeError, ValueError):
                        pass
                if item.get("addressed_speaker_id") is not None and str(item.get("addressed_speaker_id")).strip():
                    entry["addressed_speaker_id"] = str(item["addressed_speaker_id"]).strip()[:64]
                if isinstance(item.get("addressed_speaker_name"), str) and item["addressed_speaker_name"].strip():
                    entry["addressed_speaker_name"] = item["addressed_speaker_name"].strip()[:48]
                if isinstance(item.get("text"), str) and item["text"].strip():
                    entry["text"] = item["text"].strip()[:240]
                if entry:
                    cleaned_sends.append(entry)
            if cleaned_sends:
                model_facts["recent_bot_send_returns"] = cleaned_sends
    if isinstance(facts.get("group_continuation"), Mapping):
        model_facts["group_continuation"] = {
            key: facts["group_continuation"][key]
            for key in ("enabled", "used_turns", "pending_turns", "max_turns", "seconds", "limit_reached")
            if key in facts["group_continuation"]
        }
    if isinstance(facts.get("group_participation_policy"), Mapping):
        model_facts["group_participation_policy"] = {
            key: facts["group_participation_policy"][key]
            for key in (
                "question_enabled",
                "interjection_enabled",
                "mention_force_reply_enabled",
                "question_threshold",
                "cooldown_seconds",
            )
            if key in facts["group_participation_policy"]
        }
    if isinstance(facts.get("question_reference"), Mapping):
        model_facts["question_reference"] = {"score": facts["question_reference"].get("score", 0)}
    if isinstance(facts.get("recent_private_messages"), (list, tuple)):
        priv_limit = _bundle_ctx_int(context_limits, "private_messages", 4)
        priv_chars = _bundle_ctx_int(context_limits, "private_msg_chars", 360)
        model_facts["recent_private_messages"] = [
            {
                "role": item.get("role"),
                "text": str(item.get("text") or "")[:priv_chars],
            }
            for item in facts["recent_private_messages"][-priv_limit:]
            if isinstance(item, Mapping) and str(item.get("text") or "").strip()
        ]
    if isinstance(facts.get("speaker_display_name"), str) and facts["speaker_display_name"].strip():
        model_facts["speaker_display_name"] = facts["speaker_display_name"].strip()[:48]
    if isinstance(facts.get("recent_group_messages"), (list, tuple)):
        grp_limit = _bundle_ctx_int(
            context_limits,
            "group_member_messages",
            _bundle_ctx_int(context_limits, "group_messages", 18),
        )
        grp_chars = _bundle_ctx_int(context_limits, "group_msg_chars", 260)
        recent_group_items = []
        for item in facts["recent_group_messages"][-grp_limit:]:
            if not isinstance(item, Mapping) or not str(item.get("text") or "").strip():
                continue
            cleaned_item = {
                "speaker_id": item.get("speaker_id"),
                "text": str(item.get("text") or "")[:grp_chars],
                "received_at": str(item.get("received_at") or "")[:64],
            }
            dn = str(item.get("display_name") or "").strip()[:48]
            if dn:
                cleaned_item["display_name"] = dn
            if isinstance(item.get("to"), (list, tuple)) and item["to"]:
                cleaned_item["to"] = [str(x)[:32] for x in item["to"][:3]]
            if isinstance(item.get("reply_to"), str) and item["reply_to"].strip():
                cleaned_item["reply_to"] = item["reply_to"].strip()[:80]
            recent_group_items.append(cleaned_item)
        model_facts["recent_group_messages"] = recent_group_items
    if isinstance(facts.get("recent_group_bot_messages"), (list, tuple)):
        bot_limit = _bundle_ctx_int(context_limits, "group_bot_messages", 8)
        bot_chars = _bundle_ctx_int(context_limits, "group_msg_chars", 260)
        model_facts["recent_group_bot_messages"] = [
            {
                "text": str(item.get("text") or "")[:bot_chars],
                "returned_at": str(item.get("returned_at") or "")[:64],
            }
            for item in facts["recent_group_bot_messages"][-bot_limit:]
            if isinstance(item, Mapping) and str(item.get("text") or "").strip()
        ]
    if isinstance(facts.get("role_state_summary"), Mapping) and facts["role_state_summary"]:
        model_facts["role_state_summary"] = {
            str(key)[:40]: (val if type(val) in (bool, int) else str(val)[:80])
            for key, val in facts["role_state_summary"].items()
        }
    if isinstance(bundle_context, Mapping) and bundle_context:
        clean_ctx: dict[str, Any] = {}
        for key, value in bundle_context.items():
            if type(value) is bool:
                clean_ctx[str(key)[:48]] = value
            elif isinstance(value, (list, tuple)):
                clean_ctx[str(key)[:48]] = [str(item)[:48] for item in value[:12]]
            elif isinstance(value, str) and value.strip():
                clean_ctx[str(key)[:48]] = value.strip()[:120]
        if clean_ctx:
            model_facts["bundle_context"] = clean_ctx
    document = {
        "current_message": model_facts["user_text"],
        "facts": model_facts,
        "decision_fields": list(questions.keys()),
    }
    return json.dumps(document, ensure_ascii=False, separators=(",", ":"))


def _extract_choice(answer: Any) -> str | None:
    if isinstance(answer, str):
        cleaned = answer.strip()
        return cleaned or None
    if isinstance(answer, Mapping):
        if answer.get("type") not in (None, "choice"):
            return None
        choice = answer.get("choice")
        if isinstance(choice, str) and choice.strip():
            return choice.strip()
    return None


def _extract_confidence(answer: Any, raw_choice: str | None = None) -> float | None:
    if not isinstance(answer, Mapping):
        return None
    for key in ("answer_confidence", "confidence"):
        raw = answer.get(key)
        if not isinstance(raw, bool) and isinstance(raw, numbers.Real):
            val = float(raw)
            if math.isfinite(val) and -1e-9 <= val <= 1.0 + 1e-9:
                return round(min(1.0, max(0.0, val)), 6)
    probs = answer.get("probabilities")
    choice_key = raw_choice or (answer.get("choice") if isinstance(answer.get("choice"), str) else None)
    if isinstance(probs, Mapping) and isinstance(choice_key, str) and choice_key in probs:
        raw = probs.get(choice_key)
        if not isinstance(raw, bool) and isinstance(raw, numbers.Real):
            val = float(raw)
            if math.isfinite(val) and -1e-9 <= val <= 1.0 + 1e-9:
                return round(min(1.0, max(0.0, val)), 6)
    return None


def parse_turn_intent_bundle(
    raw_result: Any,
    *,
    asked_questions: Mapping[str, Any] | None = None,
    scope_kind: str = "private",
) -> TurnIntentBundle:
    """Strictly parse and validate Laya batch answers into a ``TurnIntentBundle``.

    Invalid or unexpected values are safely dropped instead of corrupting
    downstream consumers. If no valid head can be extracted, returns a
    ``TurnIntentBundle`` with ``source="fallback"``.
    """
    scope = _normalize_scope_kind(scope_kind)
    if not isinstance(raw_result, Mapping):
        return TurnIntentBundle.fallback(scope_kind=scope)
    answers = raw_result.get("answers") if isinstance(raw_result.get("answers"), Mapping) else raw_result
    if not isinstance(answers, Mapping) or not answers:
        return TurnIntentBundle.fallback(scope_kind=scope)

    parsed: dict[str, str] = {}
    confidences: dict[str, float] = {}
    evaluated: list[str] = []
    for head in ALL_BUNDLE_HEADS:
        if asked_questions is not None and head not in asked_questions:
            continue
        if head not in answers:
            continue
        raw_ans = answers.get(head)
        raw_choice = _extract_choice(raw_ans)
        choice = raw_choice
        if asked_questions is not None:
            criteria = (asked_questions.get(head) or {}).get("criteria")
            if isinstance(criteria, Mapping) and choice not in criteria:
                continue
        # Validate the model-facing label first, then keep the v1 bundle vocabulary.
        if head == "media_request" and choice == "opt_out":
            choice = "text_only"
        if choice is None or choice not in HEAD_CHOICES[head]:
            continue
        parsed[head] = choice
        evaluated.append(head)
        conf = _extract_confidence(raw_ans, raw_choice=raw_choice)
        if conf is not None:
            confidences[head] = conf

    if not evaluated:
        return TurnIntentBundle.fallback(scope_kind=scope)

    host_tool_options: tuple[str, ...] = ()
    if "host_tool_hint" in evaluated and asked_questions is not None:
        criteria = (asked_questions.get("host_tool_hint") or {}).get("criteria")
        if isinstance(criteria, Mapping):
            host_tool_options = tuple(
                str(opt) for opt in criteria.keys()
                if str(opt) in HEAD_CHOICES["host_tool_hint"]
            )

    extension_control_options: tuple[str, ...] = ()
    if "active_extension_control" in evaluated and asked_questions is not None:
        criteria = (asked_questions.get("active_extension_control") or {}).get("criteria")
        if isinstance(criteria, Mapping):
            extension_control_options = tuple(
                str(opt) for opt in criteria.keys()
                if str(opt) in HEAD_CHOICES["active_extension_control"]
            )

    return TurnIntentBundle(
        turn_posture=parsed.get("turn_posture", "casual"),
        media_request=parsed.get("media_request", "none"),
        turn_tone=parsed.get("turn_tone", "neutral"),
        memory_recall_need=parsed.get("memory_recall_need", "light"),
        sticker_pref_signal=parsed.get("sticker_pref_signal"),
        voice_lang=parsed.get("voice_lang"),
        wake_urgency=parsed.get("wake_urgency"),
        private_closing_intent=parsed.get("private_closing_intent"),
        group_mood=parsed.get("group_mood"),
        host_tool_hint=parsed.get("host_tool_hint"),
        memory_query_focus=parsed.get("memory_query_focus"),
        affect_interaction_cue=parsed.get("affect_interaction_cue"),
        active_extension_control=parsed.get("active_extension_control"),
        reply_intent=parsed.get("reply_intent"),
        reply_style=parsed.get("reply_style"),
        expression_intent=parsed.get("expression_intent"),
        temporal_recall_scope=parsed.get("temporal_recall_scope"),
        group_image_reference=parsed.get("group_image_reference"),
        harassment_triage=parsed.get("harassment_triage"),
        qq_reaction_emoji=parsed.get("qq_reaction_emoji"),
        group_repeat_worthy=parsed.get("group_repeat_worthy"),
        sticker_appropriate=parsed.get("sticker_appropriate"),
        head_confidences=confidences,
        source="laya_bundle",
        scope_kind=scope,
        evaluated_heads=tuple(evaluated),
        host_tool_options=host_tool_options,
        extension_control_options=extension_control_options,
    )


def coerce_turn_intent_bundle(value: Any) -> TurnIntentBundle | None:
    """Coerce a ``TurnIntentBundle`` or serialized mapping into a validated bundle."""
    if isinstance(value, TurnIntentBundle):
        return value
    if not isinstance(value, Mapping):
        return None
    source = value.get("source")
    if source not in BUNDLE_SOURCES:
        return None
    scope = _normalize_scope_kind(value.get("scope_kind"))
    if source == "fallback":
        return TurnIntentBundle.fallback(scope_kind=scope)
    raw_heads = value.get("evaluated_heads")
    parsed: dict[str, str] = {}
    evaluated: list[str] = []
    if isinstance(raw_heads, (list, tuple, set, frozenset)):
        candidate_heads = [str(h) for h in raw_heads if str(h) in HEAD_CHOICES]
    else:
        candidate_heads = [head for head in ALL_BUNDLE_HEADS if head in value and value[head] is not None]
    for head in ALL_BUNDLE_HEADS:
        if head not in candidate_heads:
            continue
        choice = _extract_choice(value.get(head))
        if choice is not None and choice in HEAD_CHOICES[head]:
            parsed[head] = choice
            evaluated.append(head)
    if not evaluated:
        return TurnIntentBundle.fallback(scope_kind=scope)
    raw_host_opts = value.get("host_tool_options")
    host_tool_options = (
        tuple(str(opt) for opt in raw_host_opts if str(opt) in HEAD_CHOICES["host_tool_hint"])
        if isinstance(raw_host_opts, (list, tuple, set, frozenset))
        else ()
    )
    raw_ext_opts = value.get("extension_control_options")
    extension_control_options = (
        tuple(str(opt) for opt in raw_ext_opts if str(opt) in HEAD_CHOICES["active_extension_control"])
        if isinstance(raw_ext_opts, (list, tuple, set, frozenset))
        else ()
    )
    raw_confs = value.get("head_confidences")
    head_confidences: dict[str, float] = {}
    if isinstance(raw_confs, Mapping):
        for k, v in raw_confs.items():
            if (
                isinstance(k, str)
                and k in evaluated
                and not isinstance(v, bool)
                and isinstance(v, numbers.Real)
                and math.isfinite(float(v))
                and -1e-9 <= float(v) <= 1.0 + 1e-9
            ):
                head_confidences[k] = round(min(1.0, max(0.0, float(v))), 6)
    return TurnIntentBundle(
        turn_posture=parsed.get("turn_posture", "casual"),
        media_request=parsed.get("media_request", "none"),
        turn_tone=parsed.get("turn_tone", "neutral"),
        memory_recall_need=parsed.get("memory_recall_need", "light"),
        sticker_pref_signal=parsed.get("sticker_pref_signal"),
        voice_lang=parsed.get("voice_lang"),
        wake_urgency=parsed.get("wake_urgency"),
        private_closing_intent=parsed.get("private_closing_intent"),
        group_mood=parsed.get("group_mood"),
        host_tool_hint=parsed.get("host_tool_hint"),
        memory_query_focus=parsed.get("memory_query_focus"),
        affect_interaction_cue=parsed.get("affect_interaction_cue"),
        active_extension_control=parsed.get("active_extension_control"),
        reply_intent=parsed.get("reply_intent"),
        reply_style=parsed.get("reply_style"),
        expression_intent=parsed.get("expression_intent"),
        temporal_recall_scope=parsed.get("temporal_recall_scope"),
        group_image_reference=parsed.get("group_image_reference"),
        harassment_triage=parsed.get("harassment_triage"),
        qq_reaction_emoji=parsed.get("qq_reaction_emoji"),
        group_repeat_worthy=parsed.get("group_repeat_worthy"),
        sticker_appropriate=parsed.get("sticker_appropriate"),
        head_confidences=head_confidences,
        source=source,
        scope_kind=scope,
        evaluated_heads=tuple(evaluated),
        host_tool_options=host_tool_options,
        extension_control_options=extension_control_options,
    )


__all__ = [
    "ACTIVE_EXTENSION_CONTROL_CHOICES",
    "ACTIVE_EXTENSION_DSH_CHOICES",
    "ACTIVE_EXTENSION_GAME_CHOICES",
    "AFFECT_INTERACTION_CUE_CHOICES",
    "ALL_BUNDLE_HEADS",
    "BUNDLE_SCHEMA_VERSION",
    "BUNDLE_SOURCES",
    "CONDITIONAL_HEADS",
    "CORE_HEADS",
    "GROUP_MOOD_CHOICES",
    "HEAD_CHOICES",
    "HOST_TOOL_HINT_CHOICES",
    "MEDIA_REQUEST_CHOICES",
    "MEMORY_QUERY_FOCUS_CHOICES",
    "MEMORY_RECALL_NEED_CHOICES",
    "PRIVATE_CLOSING_INTENT_CHOICES",
    "STICKER_PREF_SIGNAL_CHOICES",
    "TEMPORAL_RECALL_SCOPE_CHOICES",
    "TURN_POSTURE_CHOICES",
    "TURN_TONE_CHOICES",
    "TurnIntentBundle",
    "VOICE_LANG_CHOICES",
    "WAKE_URGENCY_CHOICES",
    "coerce_turn_intent_bundle",
    "compose_turn_intent_questions",
    "has_hard_crisis_signal",
    "parse_turn_intent_bundle",
    "render_turn_intent_state",
]
