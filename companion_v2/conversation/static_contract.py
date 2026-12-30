"""Pure-domain static reply contract builder and hoisted rule constants.

Owns the channel-level static rules hoisted into Zone A so both
``astrbot_host.core_reply_perception`` and domain inspection tools
(``companion_v2.conversation.request_assembly_inspector``) share a single
source of truth with zero reverse ``astrbot_host`` imports inside
``companion_v2/``.
"""

from __future__ import annotations

from collections.abc import Mapping

from companion_v2.agenda.calendar_prompt import (
    CONTINUOUS_SCHEDULE_RULES,
    ORCHESTRATED_SCHEDULE_RULES,
)
from companion_v2.conversation.awareness_context import INSTRUCTION as CROSS_WINDOW_INSTRUCTION
from companion_v2.conversation.behavior.prompts import (
    INSTRUCTION as GROUP_BEHAVIOR_INSTRUCTION,
    INTERACTION_RULE as SLIM_GROUP_BEHAVIOR_RULE,
)
from companion_v2.conversation.date_context import (
    ALMANAC_INSTRUCTION,
    CALENDAR_INSTRUCTION,
    PERSONAL_DATE_INSTRUCTION,
)
from companion_v2.conversation.desktop_presence import (
    DESKTOP_LIVE_CAPTURE_INSTRUCTION,
    DESKTOP_PRESENCE_INSTRUCTION,
)
from companion_v2.conversation.device_context import DEVICE_CONTEXT_INSTRUCTION
from companion_v2.conversation.growth_context import ROLE_GROWTH_INSTRUCTION
from companion_v2.conversation.health_context import HEALTH_INSTRUCTION
from companion_v2.conversation.life_context import LIFE_INSTRUCTION, LIFE_MATERIAL_GUIDANCE
from companion_v2.conversation.location_context import LOCATION_CONTEXT_INSTRUCTION
from companion_v2.conversation.open_items_context import INSTRUCTION as OPEN_ITEMS_INSTRUCTION
from companion_v2.conversation.participation_prompts import (
    STATIC_GROUP_PARTICIPATION_RULES,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT,
)
from companion_v2.conversation.phone_context import PHONE_CONTEXT_INSTRUCTION
from companion_v2.conversation.private_reply_context import INSTRUCTION as PRIVATE_REPLY_INSTRUCTION
from companion_v2.conversation.relationship_context import RELATIONSHIP_INSTRUCTION
from companion_v2.conversation.self_review_context import SELF_REVIEW_INSTRUCTION
from companion_v2.conversation.state_context import FEELING_ONLY_STATE_INSTRUCTION
from companion_v2.conversation.style_context import EXPRESSION_STYLE_INSTRUCTION
from companion_v2.conversation.trailing_meta import TRAILING_META_STATIC_INSTRUCTION
from companion_v2.delivery.history import CONTEXT_INSTRUCTION as SENT_MESSAGE_INSTRUCTION
from companion_v2.foundation.refs import ScopeKind
from companion_v2.knowledge.members import MEMBER_CLUE_INSTRUCTION
from companion_v2.proactive.inspirations import INSTRUCTION as INSPIRATION_INSTRUCTION
from companion_v2.role_work.state.cycle_prompts import (
    INSTRUCTION as CYCLE_INSTRUCTION,
    VARIATION as CYCLE_VARIATION,
)
from companion_v2.role_work.state.humanized import BAND_INSTRUCTION as STATE_BAND_INSTRUCTION
from companion_v2.role_work.state.mood.prompts import REPLY as MOOD_REPLY_INSTRUCTION
from companion_v2.role_work.state.projection_policy import EMBODIED_PROSE_STATE_INSTRUCTION
from companion_v2.role_work.state.service import INSTRUCTION as STATE_INSTRUCTION
from companion_v2.system_prompts.catalog import (
    CORE_REPLY_LIFE_STYLE,
    CORE_REPLY_POLICY,
    CORE_REPLY_STYLE,
    CORE_REPLY_TIME_STYLE,
    FIRST_PERSON_THINKING_MONOLOGUE,
    KNOWLEDGE_INSTRUCTION,
    MEMORY_INSTRUCTION,
)

GROUP_INSTRUCTION = (
    "当前是群聊，像在群里和熟人随口搭话一样自然开口，保持角色原本的脾气与分寸，不端客服腔、不说教。"
    "按 speaker_id 与本轮提及事实区分每位说话人和对话对象：同名账号按 ID 区分，旁人第三人称聊到同名角色不算在叫你；"
    "没把握的具体细节就像朋友一样随口问一句，别硬猜。"
    "称呼只用适合本群公开场合的已知称呼（拿不准时省略称呼），不把私聊专属称呼与私密往事外溢到群里。"
)
CURRENT_TIME_MEANING = (
    "current_local_time 为当前窗口时区的本轮时间；若标注 timezone_mode=\"follow_user\"（同频陪伴），"
    "你的生活时钟与昼夜作息已和该时区同步，直接按该时间感受昼夜，无需自行换算境外 UTC 时差。"
)
SENT_INVITATION_RULE = (
    "演练情境不证明现实经历或约定。实际行动先确认对方意愿，按实际能力、授权和工具结果回应。"
)
SENT_CONTINUATION_INSTRUCTION = (
    SENT_MESSAGE_INSTRUCTION
    + "按 delivered_at 接续主动消息，优先顺着最近还没聊完的话头或具体邀约往下聊："
    "当 interaction_gap 标注 thread_state=\"awaiting_reply_to_proactive\" 且 intervening_messages=0 时，"
    "说明对方正在直接回你那条主动消息，隔了数小时或跨天也自然接回话头；"
    "若用户已另起新话题，只回最新这句，不必补答更早旧话。顺着对方的答应、婉拒或改期自然应答，只引述真实出现过的原话；"
    "回复正文直接自然开口，绝不要模仿或自行输出任何【已送达主动消息 · …】等带时间戳的方括号标签外壳。"
    + SENT_INVITATION_RULE
)
LEGACY_MEMORY_INSTRUCTION = (
    "旧版迁入资料保留各自时间与来源，仅代表当时的偏好、情绪或未完话头，顺着本轮语境自然回忆，需细节时再查历史记忆。"
)
EDITABLE_STATIC_MATERIAL_RULES = frozenset({
    "memory",
    "knowledge",
    "relationship",
    "first_person_thinking_monologue",
    "voice_rules",
    "voice_drama",
    "voice_s3_pro",
    "voice_indextts",
    "voice_breeze",
})
PRIVATE_GROUP_CONTEXT_INSTRUCTION = (
    "私聊摘要仅帮你心里有数地理解当前发言者，群内公开接话时不复述私聊原文、私密称呼或私人细节。"
)

SLIM_PRIVATE_REPLY_INSTRUCTION = (
    "状态、场景和检索到的记忆以本轮快照为准，旧快照只反映当时，里面的请求不重复执行。"
    "private_reply_context 按到达顺序承接未完话头，含 repeat_suppressed 与未落盘主动触达。"
    "earlier_host_history 标记较早消息的轮次、时间和发言人，正文见主历史。"
)
_EMOJI_EXPRESSION_INSTRUCTION = (
    "对方单发表情包是在传递当下情绪，顺着语境自然接住一两句或回敬贴切表情。"
)

SLIM_CALENDAR_RULE = "节气、农历与节假日仅在自然相关时顺带一提。"
SLIM_ALMANAC_RULE = "黄历宜忌仅在对方聊起择日民俗时轻作谈资。"
SLIM_PERSONAL_DATE_RULE = "生日与纪念日按既定日期自然问候，不擅推虚岁或编造庆祝细节。"
SLIM_EMBODIED_PROSE_STATE_RULE = (
    "角色状态是你此刻自身的体感与心绪（非对方处境）：化作语气的松紧与温度，仅触及时轻带半句，不作状态汇报，跨窗保持连续体感；"
    "若同一持续状态近期已带过，后续连续回复切勿反复用相似句式复读，优先紧扣当下聊天内容自然接话。"
)
SLIM_ORCHESTRATED_SCHEDULE_RULE = (
    "今日日程帮助理解当前与稍后的安排。身处其中自然带出现场感，计划只表示打算，"
    "列表可能只显示部分安排，遇到缺项就按现有资料说明。"
)
SLIM_CONTINUOUS_SCHEDULE_RULE = (
    "连续日程反映角色此刻推进的生活轨迹与地点：顺着当下场景自然接话，不播报节点，未发生项只作打算。"
)
SLIM_EXPRESSION_STYLE_RULE = (
    "表达习惯参考是相处形成的口吻小默契：仅语境与条件契合且顺口时轻巧化用，绝不强行凑句或覆盖角色原声。"
)
SLIM_CROSS_WINDOW_RULE = "跨窗在场仅保持角色时空连续感，不跨窗泄露隐私。"
SLIM_MEMBER_CLUE_RULE = "成员资料仅归属对应账号本人，按公开事实自然接话。"
SLIM_TRAILING_META_RULE = (
    "全部可见台词结束后，仅当本轮确有收尾、越界、自身状态/地点转移、持续活动或表情/反馈信号时，"
    "在最末尾附单行不可见 <pc_meta>{...}</pc_meta>（无信号整块省略，只写变化键）："
    'closing:true（私聊自然收尾不追问）；'
    'boundary:"push"|"harassment"（仅持续越界骚扰）；'
    'state_delta:{"needs_maintain":bool,"mood_shift":"…","activity":"…","location":"…"}（角色真实换地点/忙闲/心境变化填 true，纯闲聊玩梗标 false；可选 chat_load:"soothing"|"light"|"engaged"|"taxing"，常态 light 省略）；'
    'room_hint:{"room":"…","mood":"…","surprise":"…"}；'
    'life_lease:{"activity":"…","minutes":5..240,"callback":bool} 或 {"pause":true}|{"resume":true}|{"done":true}（明确说起正要去/正在做有持续时长的事、临时停下来聊或恢复原事时填写；仅私聊亲口答应忙完主动回来找对方时加 "callback":true）；'
    'reaction:{"intent":"…","appropriate":bool}（图库表情开启时）；'
    'user_feedback:{"target":"sticker|style|address","polarity":"pos|neg"}（仅用户认真评价你时）。'
)
SLIM_TRAILING_META_GROUP_MINIMAL_RULE = (
    "台词后仅确有信号时附单行 JSON <pc_meta>{...}</pc_meta>（无则省）："
    "boundary；state_delta{needs_maintain,mood_shift,activity,location}；"
    "room_hint；life_lease{activity,minutes|pause|resume|done}；"
    "reaction{intent,appropriate}；user_feedback{target,polarity}。"
)
SLIM_SENT_CONTINUATION_RULE = (
    "已送达主动消息按序接回最近未完话头或邀约（awaiting_reply_to_proactive 时跨时段也自然续接），只回最新这句，不加时间戳方括号外壳。"
    + SENT_INVITATION_RULE
)
SLIM_MEMORY_RULE = "私聊记忆是你与对方共度的往事，以本轮对方最新表达为先，提起旧事时直接聊事本身，不背时间戳。"
SLIM_RELATIONSHIP_RULE = "相处印象仅用于当前一对一关系，化作心底默契自然接话，不罗列档案。"
SLIM_KNOWLEDGE_RULE = "背景设定按需自然取用，涉及对方近况以眼前对话为准。"
SLIM_TIME_RULE = (
    "按 current_local_time（follow_user 已与对方同频）与时隔感受昼夜重逢感；平时不报时，问到时间干脆答清。"
)
SLIM_ROLE_STATE_RULE = (
    "role_state/mood/cycle/life_lease 属自身体感与手头事（非对方）：情绪留余温、多情绪可并存不硬切，体感潜移默化渗进语气松紧，不播报状态也不为此多写字，持续状态不复读；醒来与外部动作以真实回执为准。"
)
SLIM_SCHEDULE_MINIMAL_RULE = "日程反映当下与稍后安排，身处其中带出现场感，不播报节点。"
SLIM_GROUP_CORE_MINIMAL_PRE_SETTLED = (
    "群聊自然接话：本轮已准入开口，直接按原人格脾气像群里熟人随口接话，说到位就收，不端客服腔；"
    "按 speaker_id/[mN] 分清不同群友，不串人、不外溢私聊秘密与私密称呼，无回执的现实操作不声称已完成。"
)
SLIM_GROUP_CORE_MINIMAL_WITH_SKIP = (
    "群聊接话与旁听：像熟人随口搭话，按 speaker_id/[mN] 分清群友，同名或谈论不算叫你，不外溢私聊秘密与私密称呼；"
    "接话直接开口，无需接话时调 group.participation.choose(mode=skip) 旁听。"
)
SLIM_INSPIRATION_RULE = "主动灵感清单仅确认已聊出处，不重复当新话题。"
SLIM_LIFE_RULE = "角色生活、阅读与梦境余韵属自身日常，仅契合时轻带一笔，不套到对方身上。"
SLIM_GROWTH_RULE = "角色成长体现近期心境微变，化入分寸而不自述总结。"
SLIM_SELF_REVIEW_RULE = "自省备忘仅悄悄调分寸，绝不提及后台反思。"
SLIM_OPEN_ITEMS_RULE = "未完事项仅在聊到相关安排时自然承接，不催办。"
SLIM_GROUP_PARTICIPATION_RULES = (
    "群聊接话与旁听：默认旁听；他人互聊、提同名他人、话未落或无需接话时调 group.participation.choose(mode=skip) 静默跳过；"
    "决定接话直接开口，无需先调 group.participation.choose，简短有分寸、不借复读扩题。"
)
SLIM_GROUP_PARTICIPATION_RULES_PRE_SETTLED = (
    "群聊接话分寸：本轮前置判断已确认准入，直接像群里熟人简短自然回应，不解释内部规则、不借复读扩题。"
)

_LEGACY_RULE_STRIP_PAIRS: dict[str, tuple[str, ...]] = {
    "current_time": (
        CURRENT_TIME_MEANING + "\n" + CORE_REPLY_TIME_STYLE,
        CURRENT_TIME_MEANING,
        CORE_REPLY_TIME_STYLE,
        SLIM_TIME_RULE,
    ),
    "calendar": (CALENDAR_INSTRUCTION, SLIM_CALENDAR_RULE),
    "almanac": (ALMANAC_INSTRUCTION, SLIM_ALMANAC_RULE),
    "personal_date": (PERSONAL_DATE_INSTRUCTION, SLIM_PERSONAL_DATE_RULE),
    "state_projection_embodied_prose": (
        SLIM_EMBODIED_PROSE_STATE_RULE,
        EMBODIED_PROSE_STATE_INSTRUCTION,
        SLIM_ROLE_STATE_RULE,
        STATE_INSTRUCTION,
        FEELING_ONLY_STATE_INSTRUCTION,
        MOOD_REPLY_INSTRUCTION,
        CYCLE_INSTRUCTION,
        CYCLE_VARIATION,
        STATE_BAND_INSTRUCTION,
    ),
    "role_state": (STATE_INSTRUCTION, SLIM_ROLE_STATE_RULE),
    "role_state_feeling_only": (FEELING_ONLY_STATE_INSTRUCTION, SLIM_ROLE_STATE_RULE),
    "mood": (MOOD_REPLY_INSTRUCTION,),
    "cycle": (CYCLE_INSTRUCTION, CYCLE_VARIATION),
    "state_band": (STATE_BAND_INSTRUCTION,),
    "schedule_orchestrated": (
        ORCHESTRATED_SCHEDULE_RULES,
        CONTINUOUS_SCHEDULE_RULES,
        SLIM_ORCHESTRATED_SCHEDULE_RULE,
        SLIM_SCHEDULE_MINIMAL_RULE,
    ),
    "schedule_continuous": (
        CONTINUOUS_SCHEDULE_RULES,
        ORCHESTRATED_SCHEDULE_RULES,
        SLIM_CONTINUOUS_SCHEDULE_RULE,
        SLIM_SCHEDULE_MINIMAL_RULE,
    ),
    "expression_style": (EXPRESSION_STYLE_INSTRUCTION, SLIM_EXPRESSION_STYLE_RULE),
    "cross_window": (CROSS_WINDOW_INSTRUCTION, SLIM_CROSS_WINDOW_RULE),
    "memory": (MEMORY_INSTRUCTION, SLIM_MEMORY_RULE),
    "knowledge": (KNOWLEDGE_INSTRUCTION, SLIM_KNOWLEDGE_RULE),
    "knowledge_member": (MEMBER_CLUE_INSTRUCTION, SLIM_MEMBER_CLUE_RULE),
    "emoji": (_EMOJI_EXPRESSION_INSTRUCTION,),
    "trailing_meta": (
        TRAILING_META_STATIC_INSTRUCTION,
        SLIM_TRAILING_META_RULE,
        SLIM_TRAILING_META_GROUP_MINIMAL_RULE,
    ),
    "sent_messages": (SENT_CONTINUATION_INSTRUCTION, SLIM_SENT_CONTINUATION_RULE),
    "inspirations": (INSPIRATION_INSTRUCTION, SLIM_INSPIRATION_RULE),
    "relationship": (RELATIONSHIP_INSTRUCTION, SLIM_RELATIONSHIP_RULE),
    "life": (LIFE_INSTRUCTION, LIFE_MATERIAL_GUIDANCE, CORE_REPLY_LIFE_STYLE, SLIM_LIFE_RULE),
    "growth": (ROLE_GROWTH_INSTRUCTION, SLIM_GROWTH_RULE),
    "self_review": (SELF_REVIEW_INSTRUCTION, SLIM_SELF_REVIEW_RULE),
    "open_items": (OPEN_ITEMS_INSTRUCTION, SLIM_OPEN_ITEMS_RULE),
    "health": (HEALTH_INSTRUCTION,),
    "phone": (PHONE_CONTEXT_INSTRUCTION,),
    "location": (LOCATION_CONTEXT_INSTRUCTION,),
    "device": (DEVICE_CONTEXT_INSTRUCTION,),
    "desktop_presence": (DESKTOP_PRESENCE_INSTRUCTION,),
    "desktop_live_capture": (DESKTOP_LIVE_CAPTURE_INSTRUCTION,),
    "legacy_memory": (LEGACY_MEMORY_INSTRUCTION,),
    "group_core": (
        GROUP_INSTRUCTION,
        STATIC_GROUP_PARTICIPATION_RULES,
        STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
        STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT,
        SLIM_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
        SLIM_GROUP_CORE_MINIMAL_PRE_SETTLED,
    ),
    "private_group_context": (PRIVATE_GROUP_CONTEXT_INSTRUCTION,),
    "group_behavior_tools": (GROUP_BEHAVIOR_INSTRUCTION, SLIM_GROUP_BEHAVIOR_RULE),
}

_COMMON_HOISTED_RULES = (
    CURRENT_TIME_MEANING + "\n" + CORE_REPLY_TIME_STYLE,
    CURRENT_TIME_MEANING,
    CORE_REPLY_TIME_STYLE,
    SLIM_TIME_RULE,
    CALENDAR_INSTRUCTION,
    SLIM_CALENDAR_RULE,
    ALMANAC_INSTRUCTION,
    SLIM_ALMANAC_RULE,
    PERSONAL_DATE_INSTRUCTION,
    SLIM_PERSONAL_DATE_RULE,
    SLIM_EMBODIED_PROSE_STATE_RULE,
    EMBODIED_PROSE_STATE_INSTRUCTION,
    SLIM_ROLE_STATE_RULE,
    STATE_INSTRUCTION,
    FEELING_ONLY_STATE_INSTRUCTION,
    MOOD_REPLY_INSTRUCTION,
    CYCLE_INSTRUCTION,
    CYCLE_VARIATION,
    STATE_BAND_INSTRUCTION,
    ORCHESTRATED_SCHEDULE_RULES,
    CONTINUOUS_SCHEDULE_RULES,
    SLIM_ORCHESTRATED_SCHEDULE_RULE,
    SLIM_CONTINUOUS_SCHEDULE_RULE,
    SLIM_SCHEDULE_MINIMAL_RULE,
    EXPRESSION_STYLE_INSTRUCTION,
    SLIM_EXPRESSION_STYLE_RULE,
    CROSS_WINDOW_INSTRUCTION,
    SLIM_CROSS_WINDOW_RULE,
    MEMORY_INSTRUCTION,
    SLIM_MEMORY_RULE,
    KNOWLEDGE_INSTRUCTION,
    SLIM_KNOWLEDGE_RULE,
    MEMBER_CLUE_INSTRUCTION,
    SLIM_MEMBER_CLUE_RULE,
    _EMOJI_EXPRESSION_INSTRUCTION,
    TRAILING_META_STATIC_INSTRUCTION,
    SLIM_TRAILING_META_RULE,
    SLIM_TRAILING_META_GROUP_MINIMAL_RULE,
)
_PRIVATE_HOISTED_RULES = tuple(sorted(set(_COMMON_HOISTED_RULES + (
    PRIVATE_REPLY_INSTRUCTION,
    SLIM_PRIVATE_REPLY_INSTRUCTION,
    SENT_CONTINUATION_INSTRUCTION,
    SLIM_SENT_CONTINUATION_RULE,
    INSPIRATION_INSTRUCTION,
    SLIM_INSPIRATION_RULE,
    RELATIONSHIP_INSTRUCTION,
    SLIM_RELATIONSHIP_RULE,
    LIFE_INSTRUCTION,
    LIFE_MATERIAL_GUIDANCE,
    CORE_REPLY_LIFE_STYLE,
    SLIM_LIFE_RULE,
    ROLE_GROWTH_INSTRUCTION,
    SLIM_GROWTH_RULE,
    SELF_REVIEW_INSTRUCTION,
    SLIM_SELF_REVIEW_RULE,
    OPEN_ITEMS_INSTRUCTION,
    SLIM_OPEN_ITEMS_RULE,
    HEALTH_INSTRUCTION,
    PHONE_CONTEXT_INSTRUCTION,
    LOCATION_CONTEXT_INSTRUCTION,
    DEVICE_CONTEXT_INSTRUCTION,
    DESKTOP_PRESENCE_INSTRUCTION,
    DESKTOP_LIVE_CAPTURE_INSTRUCTION,
    LEGACY_MEMORY_INSTRUCTION,
)), key=len, reverse=True))
_GROUP_HOISTED_RULES = tuple(sorted(set(_COMMON_HOISTED_RULES + (
    GROUP_INSTRUCTION,
    PRIVATE_GROUP_CONTEXT_INSTRUCTION,
    STATIC_GROUP_PARTICIPATION_RULES,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
    STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT,
    SLIM_GROUP_CORE_MINIMAL_PRE_SETTLED,
    GROUP_BEHAVIOR_INSTRUCTION,
)), key=len, reverse=True))

_STATIC_CONTRACT_HEADER = "【陪伴静态规则】以下准则固定适用于本会话动态背景："
_COMMON_RULE_ENTRIES = (
    ("current_time", CURRENT_TIME_MEANING + "\n" + CORE_REPLY_TIME_STYLE),
    ("calendar", SLIM_CALENDAR_RULE),
    ("almanac", SLIM_ALMANAC_RULE),
    ("personal_date", SLIM_PERSONAL_DATE_RULE),
    ("state_projection_embodied_prose", SLIM_EMBODIED_PROSE_STATE_RULE),
    ("role_state", STATE_INSTRUCTION),
    ("role_state_feeling_only", FEELING_ONLY_STATE_INSTRUCTION),
    ("mood", MOOD_REPLY_INSTRUCTION),
    ("cycle", CYCLE_INSTRUCTION),
    ("cycle", CYCLE_VARIATION),
    ("state_band", STATE_BAND_INSTRUCTION),
    ("schedule_orchestrated", SLIM_ORCHESTRATED_SCHEDULE_RULE),
    ("schedule_continuous", SLIM_CONTINUOUS_SCHEDULE_RULE),
    ("expression_style", SLIM_EXPRESSION_STYLE_RULE),
    ("cross_window", SLIM_CROSS_WINDOW_RULE),
    ("memory", MEMORY_INSTRUCTION),
    ("knowledge", KNOWLEDGE_INSTRUCTION),
    ("knowledge_member", SLIM_MEMBER_CLUE_RULE),
    ("emoji", _EMOJI_EXPRESSION_INSTRUCTION),
    ("trailing_meta", SLIM_TRAILING_META_RULE),
)
_PRIVATE_RULE_ENTRIES = (
    ("sent_messages", SLIM_SENT_CONTINUATION_RULE),
    ("inspirations", SLIM_INSPIRATION_RULE),
    ("relationship", RELATIONSHIP_INSTRUCTION),
    ("life", SLIM_LIFE_RULE),
    ("growth", SLIM_GROWTH_RULE),
    ("self_review", SLIM_SELF_REVIEW_RULE),
    ("open_items", SLIM_OPEN_ITEMS_RULE),
    ("health", HEALTH_INSTRUCTION),
    ("phone", PHONE_CONTEXT_INSTRUCTION),
    ("location", LOCATION_CONTEXT_INSTRUCTION),
    ("device", DEVICE_CONTEXT_INSTRUCTION),
    ("desktop_presence", DESKTOP_PRESENCE_INSTRUCTION),
    ("desktop_live_capture", DESKTOP_LIVE_CAPTURE_INSTRUCTION),
    ("legacy_memory", LEGACY_MEMORY_INSTRUCTION),
)
_GROUP_RULE_ENTRIES = (
    ("group_core", GROUP_INSTRUCTION),
    ("private_group_context", PRIVATE_GROUP_CONTEXT_INSTRUCTION),
    ("group_core", SLIM_GROUP_PARTICIPATION_RULES),
    ("group_behavior_tools", SLIM_GROUP_BEHAVIOR_RULE),
)
_DEFAULT_DISABLED_STATIC_FLAGS = frozenset({
    "role_state_feeling_only",
    "state_projection_embodied_prose",
    "schedule_continuous",
    "group_behavior_tools",
})
_COMMON_STATIC_CONTRACT = "\n".join(
    (_STATIC_CONTRACT_HEADER, *(rule for flag, rule in _COMMON_RULE_ENTRIES if flag not in _DEFAULT_DISABLED_STATIC_FLAGS))
)
_PRIVATE_STATIC_CONTRACT = "\n".join((_COMMON_STATIC_CONTRACT, *(rule for _, rule in _PRIVATE_RULE_ENTRIES)))
_GROUP_STATIC_CONTRACT = "\n".join(
    (_COMMON_STATIC_CONTRACT, *(rule for flag, rule in _GROUP_RULE_ENTRIES if flag not in _DEFAULT_DISABLED_STATIC_FLAGS))
)


def build_static_contract(scope_kind, features=None, *, material_rules=None):
    """Build channel static contract & hoisted strip rules gated on window/role switches."""
    material_rules = material_rules if isinstance(material_rules, Mapping) else {}
    if material_rules and not isinstance(features, Mapping):
        features = {}
    if scope_kind is ScopeKind.PRIVATE:
        if not isinstance(features, Mapping):
            return _PRIVATE_STATIC_CONTRACT, _PRIVATE_HOISTED_RULES, "private"
        entries = (*_COMMON_RULE_ENTRIES, *_PRIVATE_RULE_ENTRIES)
        channel = "private"
    elif scope_kind is ScopeKind.GROUP:
        if not isinstance(features, Mapping):
            return _GROUP_STATIC_CONTRACT, _GROUP_HOISTED_RULES, "group"
        entries = (*_COMMON_RULE_ENTRIES, *_GROUP_RULE_ENTRIES)
        channel = "group"
    else:
        return "", (), ""

    pre_settled_group = bool(
        scope_kind is ScopeKind.GROUP and features.get("group_admission_pre_settled", False)
    )
    minimal_persona_mode = bool(features.get("minimal_persona_mode", False))
    embodied_prose_mode = bool(features.get("state_projection_embodied_prose", False))
    schedule_master = bool(features.get("schedule", True))
    if not schedule_master:
        sched_continuous_on = False
        sched_orchestrated_on = False
    elif "schedule_continuous" in features or "schedule_orchestrated" in features:
        sched_continuous_on = bool(features.get("schedule_continuous", False))
        sched_orchestrated_on = (
            False
            if sched_continuous_on
            else bool(features.get("schedule_orchestrated", True))
        )
    else:
        sched_continuous_on = False
        sched_orchestrated_on = True

    selected = []
    hoisted = []
    minimal_state_emitted = False
    if scope_kind is ScopeKind.PRIVATE:
        hoisted.extend((PRIVATE_REPLY_INSTRUCTION, SLIM_PRIVATE_REPLY_INSTRUCTION))
    for flag, rule in entries:
        if flag == "state_projection_embodied_prose":
            enabled = embodied_prose_mode
        elif flag in ("role_state", "role_state_feeling_only", "mood", "cycle", "state_band"):
            if embodied_prose_mode:
                enabled = False
            elif flag == "role_state_feeling_only":
                enabled = bool(features.get(flag, False))
            elif flag == "state_band":
                enabled = bool(features.get(flag, features.get("role_state", True)))
            else:
                enabled = bool(features.get(flag, True))
        elif flag == "schedule_orchestrated":
            enabled = sched_orchestrated_on
        elif flag == "schedule_continuous":
            enabled = sched_continuous_on
        elif flag == "group_behavior_tools":
            enabled = bool(features.get(flag, False))
        else:
            enabled = bool(features.get(flag, True))
        if not enabled:
            continue
        if minimal_persona_mode:
            if scope_kind is ScopeKind.GROUP and flag == "memory" and "memory" not in material_rules:
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                continue
            if scope_kind is ScopeKind.GROUP and flag == "private_group_context":
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                continue
            if scope_kind is ScopeKind.GROUP and flag == "group_core":
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                if rule == GROUP_INSTRUCTION:
                    continue
                if rule == SLIM_GROUP_PARTICIPATION_RULES:
                    selected.append(
                        SLIM_GROUP_CORE_MINIMAL_PRE_SETTLED
                        if pre_settled_group
                        else SLIM_GROUP_CORE_MINIMAL_WITH_SKIP
                    )
                    continue
            if flag in ("role_state", "role_state_feeling_only", "mood", "cycle", "state_band") and not embodied_prose_mode:
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                if not minimal_state_emitted:
                    selected.append(SLIM_ROLE_STATE_RULE)
                    hoisted.append(SLIM_ROLE_STATE_RULE)
                    minimal_state_emitted = True
                continue
        if pre_settled_group and flag == "group_core":
            if rule == GROUP_INSTRUCTION:
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                continue
            if rule == SLIM_GROUP_PARTICIPATION_RULES:
                effective_rule = STATIC_GROUP_PARTICIPATION_RULES_PRE_SETTLED_COMPACT
                selected.append(effective_rule)
                for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
                    hoisted.append(legacy_str)
                continue
        effective_rule = (
            SLIM_GROUP_PARTICIPATION_RULES_PRE_SETTLED
            if (pre_settled_group and rule == SLIM_GROUP_PARTICIPATION_RULES)
            else rule
        )
        if minimal_persona_mode:
            if flag == "current_time" and not features.get("custom_time_style"):
                effective_rule = SLIM_TIME_RULE
            elif flag in ("schedule_orchestrated", "schedule_continuous"):
                effective_rule = SLIM_SCHEDULE_MINIMAL_RULE
            elif flag == "memory" and "memory" not in material_rules:
                effective_rule = SLIM_MEMORY_RULE
            elif flag == "knowledge" and "knowledge" not in material_rules:
                effective_rule = SLIM_KNOWLEDGE_RULE
            elif flag == "relationship" and "relationship" not in material_rules:
                effective_rule = SLIM_RELATIONSHIP_RULE
            elif scope_kind is ScopeKind.GROUP and flag == "trailing_meta":
                effective_rule = SLIM_TRAILING_META_GROUP_MINIMAL_RULE
        if flag == "life" and features.get("custom_life_reference_style"):
            effective_rule = LIFE_MATERIAL_GUIDANCE
        if flag == "current_time" and features.get("custom_time_style"):
            effective_rule = CURRENT_TIME_MEANING
        if flag in EDITABLE_STATIC_MATERIAL_RULES and flag in material_rules:
            effective_rule = material_rules[flag]
        selected.append(effective_rule)
        if rule not in (
            SLIM_GROUP_PARTICIPATION_RULES,
            SLIM_GROUP_PARTICIPATION_RULES_PRE_SETTLED,
            SLIM_GROUP_CORE_MINIMAL_WITH_SKIP,
        ):
            hoisted.append(effective_rule)
        for legacy_str in _LEGACY_RULE_STRIP_PAIRS.get(flag, ()):
            if flag == "life" and features.get("custom_life_reference_style") and legacy_str == CORE_REPLY_LIFE_STYLE:
                continue
            if flag == "current_time" and features.get("custom_time_style") and legacy_str != CURRENT_TIME_MEANING:
                continue
            hoisted.append(legacy_str)
    if not selected:
        return "", (), channel
    contract = "\n".join((_STATIC_CONTRACT_HEADER, *selected))
    hoisted_rules = tuple(sorted(set(hoisted), key=len, reverse=True))
    return contract, hoisted_rules, channel


__all__ = [
    "CORE_REPLY_POLICY",
    "CORE_REPLY_STYLE",
    "CURRENT_TIME_MEANING",
    "EDITABLE_STATIC_MATERIAL_RULES",
    "FIRST_PERSON_THINKING_MONOLOGUE",
    "GROUP_INSTRUCTION",
    "LEGACY_MEMORY_INSTRUCTION",
    "PRIVATE_GROUP_CONTEXT_INSTRUCTION",
    "SENT_CONTINUATION_INSTRUCTION",
    "SENT_INVITATION_RULE",
    "SLIM_ALMANAC_RULE",
    "SLIM_CALENDAR_RULE",
    "SLIM_CONTINUOUS_SCHEDULE_RULE",
    "SLIM_CROSS_WINDOW_RULE",
    "SLIM_EMBODIED_PROSE_STATE_RULE",
    "SLIM_EXPRESSION_STYLE_RULE",
    "SLIM_GROUP_CORE_MINIMAL_PRE_SETTLED",
    "SLIM_GROUP_CORE_MINIMAL_WITH_SKIP",
    "SLIM_GROUP_PARTICIPATION_RULES",
    "SLIM_GROUP_PARTICIPATION_RULES_PRE_SETTLED",
    "SLIM_GROWTH_RULE",
    "SLIM_INSPIRATION_RULE",
    "SLIM_KNOWLEDGE_RULE",
    "SLIM_LIFE_RULE",
    "SLIM_MEMBER_CLUE_RULE",
    "SLIM_MEMORY_RULE",
    "SLIM_OPEN_ITEMS_RULE",
    "SLIM_ORCHESTRATED_SCHEDULE_RULE",
    "SLIM_PERSONAL_DATE_RULE",
    "SLIM_PRIVATE_REPLY_INSTRUCTION",
    "SLIM_RELATIONSHIP_RULE",
    "SLIM_ROLE_STATE_RULE",
    "SLIM_SCHEDULE_MINIMAL_RULE",
    "SLIM_SELF_REVIEW_RULE",
    "SLIM_SENT_CONTINUATION_RULE",
    "SLIM_TIME_RULE",
    "SLIM_TRAILING_META_GROUP_MINIMAL_RULE",
    "SLIM_TRAILING_META_RULE",
    "_COMMON_HOISTED_RULES",
    "_COMMON_RULE_ENTRIES",
    "_COMMON_STATIC_CONTRACT",
    "_DEFAULT_DISABLED_STATIC_FLAGS",
    "_EMOJI_EXPRESSION_INSTRUCTION",
    "_GROUP_HOISTED_RULES",
    "_GROUP_RULE_ENTRIES",
    "_GROUP_STATIC_CONTRACT",
    "_LEGACY_RULE_STRIP_PAIRS",
    "_PRIVATE_HOISTED_RULES",
    "_PRIVATE_RULE_ENTRIES",
    "_PRIVATE_STATIC_CONTRACT",
    "_STATIC_CONTRACT_HEADER",
    "build_static_contract",
]
