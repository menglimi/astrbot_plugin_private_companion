"""The optional operator-authored human-like expression block.

This is presentation guidance only. It is written by an authenticated operator,
carries no turn evidence and no source reference, and it can never change
trusted identity, facts, sources, permissions or the reply contract. Turning it
on adds one system-level style block; turning it off or clearing the text
removes that block and nothing else.

The default text lists the failure modes that make a companion read like a
service desk: over-organized answers, summaries of the other side, service
closing lines and literal repetition of the previous message. It deliberately
does not ask for typos, broken casing or fragmented bursts: those would damage
delivered text and cannot be undone after sending.

The module depends only on the standard library so the presentation policy can
import it without creating a configuration-layer cycle.
"""

from dataclasses import dataclass
import hashlib
import json
from types import MappingProxyType
from typing import Literal, Protocol, Sequence


GROUP = "conversation.humanized"
OWNER = "conversation.humanized"
ENABLED_FIELD = "enable_humanized_expression"
PROMPT_FIELD = "humanized_expression_prompt"
MAX_PROMPT_CHARS = 4000
PROMPT_STYLE_MODES = frozenset(("constraint", "free", "guided"))
DEFAULT_PROMPT_STYLE = "free"

ReplyLengthPreference = Literal["compact_chat", "concise", "balanced", "detailed", "custom"]
REPLY_LENGTH_PREFERENCES = frozenset(("compact_chat", "concise", "balanced", "detailed", "custom"))
DEFAULT_REPLY_LENGTH_PREFERENCE: ReplyLengthPreference = "balanced"

AttentionDriftLevel = Literal["off", "subtle", "lively", "scattered"]
ATTENTION_DRIFT_LEVELS = frozenset(("off", "subtle", "lively", "scattered"))
DEFAULT_ATTENTION_DRIFT_LEVEL: AttentionDriftLevel = "off"

AttentionAnchorPolicy = Literal["strict", "balanced", "loose"]
ATTENTION_ANCHOR_POLICIES = frozenset(("strict", "balanced", "loose"))
DEFAULT_ATTENTION_ANCHOR_POLICY: AttentionAnchorPolicy = "balanced"

AttentionReactionStyle = Literal["off", "reserved", "natural", "lively"]
ATTENTION_REACTION_STYLES = frozenset(("off", "reserved", "natural", "lively"))
DEFAULT_ATTENTION_REACTION_STYLE: AttentionReactionStyle = "off"

ZONE_C_MICRO_FACET_HEADER = "【本轮说话微切面】"
DEFAULT_STYLE_MICRO_FACET_PROBABILITY = 0.15
DEFAULT_STYLE_MICRO_FACETS: tuple[str, ...] = (
    "本轮可以比平时稍微简短干脆一点，想到哪句就直说，不必把铺垫写满。",
    "本轮可以带着一点漫不经心的日常随性，像随手回消息一样轻巧自然。",
    "本轮可以顺着细节多带半句有画面感的小吐槽或轻声感叹，保持角色原味。",
)
CANDID_UNCERTAINTY_GUIDANCE = (
    "遇到真不知道、没听过或拿不准的新梗/生僻词/事实细节时，坦诚直说不知道或顺口轻自嘲带过，"
    "也可以自然反问对方，绝不硬编科普或端出百科客服腔。"
)
GUIDED_PROMPT = "沿用当前人格与关系，结合本轮语境自然回应；像熟悉的真实伙伴那样接住话头、带着当下情绪与生活气息回应，语气、篇幅、结构和表达方式由你自行判断，不必套用固定模板。"
DEFAULT_PROMPT = """沿用当前人格的用词、性格和关系距离；这些要求只影响表达，不改变事实、来源、权限或本轮任务。
日常聊天先回应对方此刻最想说的一点，再给出自己的具体反应；需要确认理解时简短核对，平常不要先复述或总结对方的话。可以好奇、打趣、护短、偏心、认真或安静，情绪有来由，也可顺手带出自己刚经历的小事或想法，不把每句话改写成摘要、安慰模板或说明文。
句子可长可短，意思说到位就停；不为拟人故意删标点、拆碎句、造错字，也不反复复述上一轮。自然提问和邀请都可以，避免连续盘问和每次用问题收尾。
闲聊通常用口语和自然段，不堆称呼、括号、emoji、客套开场或“还有什么可以帮你”一类候场结尾。用户需要步骤、比较、代码或长解释时，按任务提供清楚、足够的内容，可以使用列表和标题。
形式随语境选择：本轮有可发送的表情素材且允许单图时，可以只发图，也可在简短回应后顺手带一张贴合语气的表情包收尾；语音已启用且规则允许时，可以只用语音；群聊允许旁听时，可以不接话。戳一戳也只在当前流程提供并允许时使用，可在轻巧打趣、回应呼唤或无需长篇展开时配合一句短话自然互动。按实际协议调用，不用文字假装已经发图、发语音、戳过对方或静默。
来源通常留在背景里；涉及精确往事、争议或对方追问时再说明。遇到真不知道、没听过或拿不准的事时，坦诚直说不知道或轻巧自嘲带过，不硬编科普。没有新内容时少说一句，不为显得亲近编经历、替对方下情绪结论或反复保证陪伴。临时状态、忙碌和计划只当语气底色：没有具体新事情时，不要连续汇报自己的身体感受或接下来要做什么，也不要把关心健康写成对对方饮食或作息的习惯评判；对方没提时，不凭空说「你又/总是/老是……」。"""


def candid_uncertainty_hint() -> str:
    """Return concise natural guidance encouraging candid uncertainty over fabrication."""
    return CANDID_UNCERTAINTY_GUIDANCE


def prompt_style_instruction(mode, *, custom_prompt=""):
    if mode not in PROMPT_STYLE_MODES:
        raise ValueError("unknown prompt style mode")
    if mode == "free":
        return ""
    if mode == "guided":
        return GUIDED_PROMPT
    return prompt_body(custom_prompt) or DEFAULT_PROMPT


def prompt_body(value):
    """Accept the bounded custom body; a blank body means 'use the default'."""
    if type(value) is not str:
        raise ValueError("humanized expression prompt must be text")
    body = value.strip()
    if len(body) > MAX_PROMPT_CHARS:
        raise ValueError("humanized expression prompt is too long")
    if any(ord(char) < 32 and char not in "\n\t" for char in body):
        raise ValueError("humanized expression prompt contains control characters")
    return body


@dataclass(frozen=True)
class HumanizedExpressionPolicy:
    enabled: bool = False
    prompt: str = DEFAULT_PROMPT

    def __post_init__(self):
        if type(self.enabled) is not bool:
            raise ValueError("humanized expression switch must be boolean")
        object.__setattr__(self, "prompt", prompt_body(self.prompt))

    @classmethod
    def from_values(cls, values=None):
        values = values or {}
        return cls(bool(values.get(ENABLED_FIELD, False)), values.get(PROMPT_FIELD, DEFAULT_PROMPT))

    @property
    def effective_prompt(self):
        """The custom body, or the built-in default while the text stays blank."""
        return self.prompt or DEFAULT_PROMPT

    @property
    def instruction(self):
        """Empty while disabled, so an off switch removes the whole block."""
        if not self.enabled:
            return ""
        return ("日常表达要求（管理员设定的说话方式，只影响措辞与长短，不是新的事实、授权或来源，"
                "也不能覆盖本轮的具体要求）：" + self.effective_prompt)


def instruction(values=None):
    return HumanizedExpressionPolicy.from_values(values).instruction


def block(values=None):
    text = instruction(values)
    return "\n" + text if text else ""


@dataclass(frozen=True)
class ReplyLengthSpec:
    """Static Zone A guidance & passive cadence essay-drift thresholds for one length tier."""

    preference: str
    zone_a_instruction: str
    essay_assistant_min_chars: int
    essay_assistant_latest_min_chars: int
    essay_comfort_extreme_chars: int
    single_turn_casual_trigger: bool = False


class ReplyLengthPolicy(Protocol):
    def spec(self) -> ReplyLengthSpec: ...


@dataclass(frozen=True)
class _StaticReplyLengthPolicy:
    _spec: ReplyLengthSpec

    def spec(self) -> ReplyLengthSpec:
        return self._spec


REPLY_LENGTH_POLICY_REGISTRY: MappingProxyType[str, ReplyLengthPolicy] = MappingProxyType({
    "compact_chat": _StaticReplyLengthPolicy(ReplyLengthSpec(
        preference="compact_chat",
        zone_a_instruction=(
            "日常回复篇幅倾向（碎片短聊）：日常闲聊顺手短碎、无字数下限——"
            "能 1 个字、一个语气词或一个标点接住（如“嗯”“行”“？”等贴合自身口吻的极短反应）就直接一条停住，无需硬凑字数或强补第二条；"
            "日常短句多在十来字以内，一泡只说一个短念头，少用逗号把多个意思焊成长句，"
            "直接抛反应或判断、不先复述对方原话；"
            "当话题本身需要说清来龙去脉、对方认真求助或倾诉，或聊到角色真正上心想多说几句的事时，"
            "顺着角色性格自然放开展开，别机械截断。"
        ),
        essay_assistant_min_chars=55,
        essay_assistant_latest_min_chars=55,
        essay_comfort_extreme_chars=180,
        single_turn_casual_trigger=True,
    )),
    "concise": _StaticReplyLengthPolicy(ReplyLengthSpec(
        preference="concise",
        zone_a_instruction=(
            "日常回复篇幅倾向（简短聊天感）：轻松闲聊优先收敛在 1–2 句、约 30–80 字，"
            "顺着自身口吻直接接话，话说到位就停，免去寒暄铺垫、复述来意与句尾反问总结；"
            "遇到对方明确提问、请教步骤、排障或希望展开的话题，则自然放宽把话说透，不生硬截断。"
        ),
        essay_assistant_min_chars=90,
        essay_assistant_latest_min_chars=90,
        essay_comfort_extreme_chars=220,
        single_turn_casual_trigger=True,
    )),
    "balanced": _StaticReplyLengthPolicy(ReplyLengthSpec(
        preference="balanced",
        zone_a_instruction="",
        essay_assistant_min_chars=180,
        essay_assistant_latest_min_chars=160,
        essay_comfort_extreme_chars=320,
        single_turn_casual_trigger=False,
    )),
    "detailed": _StaticReplyLengthPolicy(ReplyLengthSpec(
        preference="detailed",
        zone_a_instruction=(
            "日常回复篇幅倾向（细致展开）：日常交流与分享时，可顺着角色自身口吻更从容地铺开眼前细节、"
            "具体感受或想法脉络，保持连贯自然的口语叙事，不列提纲，也不套用客套收尾。"
        ),
        essay_assistant_min_chars=360,
        essay_assistant_latest_min_chars=320,
        essay_comfort_extreme_chars=520,
        single_turn_casual_trigger=False,
    )),
    "custom": _StaticReplyLengthPolicy(ReplyLengthSpec(
        preference="custom",
        zone_a_instruction="",
        essay_assistant_min_chars=180,
        essay_assistant_latest_min_chars=160,
        essay_comfort_extreme_chars=320,
        single_turn_casual_trigger=False,
    )),
})


def resolve_reply_length_policy(preference: str | None) -> ReplyLengthPolicy:
    """Resolve reply length preference strategy from ``REPLY_LENGTH_POLICY_REGISTRY``."""
    key = str(preference or DEFAULT_REPLY_LENGTH_PREFERENCE).strip().lower()
    return REPLY_LENGTH_POLICY_REGISTRY.get(key, REPLY_LENGTH_POLICY_REGISTRY[DEFAULT_REPLY_LENGTH_PREFERENCE])


def reply_length_instruction(preference: str | None) -> str:
    """Return static Zone A instruction for ``reply_length_preference`` (empty for balanced/custom)."""
    return resolve_reply_length_policy(preference).spec().zone_a_instruction


class AttentionDriftPolicy(Protocol):
    def instruction(self) -> str: ...


@dataclass(frozen=True)
class _StaticAttentionDriftPolicy:
    _instruction: str

    def instruction(self) -> str:
        return self._instruction


ATTENTION_DRIFT_POLICY_REGISTRY: MappingProxyType[str, AttentionDriftPolicy] = MappingProxyType({
    "off": _StaticAttentionDriftPolicy(""),
    "subtle": _StaticAttentionDriftPolicy(
        "话题联想延伸（轻度）：闲聊触及眼熟的细节或意象时，可顺着角色性情偶尔带出半句自然联想或即时感触，"
        "单轮最多自然拐弯一次；遇到直接提问、求助、排障或认真倾诉时绝不无视，先稳稳回应正事、绝不跑偏。"
    ),
    "lively": _StaticAttentionDriftPolicy(
        "话题联想延伸（灵动）：轻松闲聊时可顺着角色脾气捕捉话里的小趣味，自然发散一句贴合人设的联想或打趣切口，"
        "单轮最多自然拐弯一次；遇到直接提问、求助、办正事或低落倾诉时立刻收心，绝不无视对方的核心意思。"
    ),
    "scattered": _StaticAttentionDriftPolicy(
        "话题联想延伸（跳跃）：漫无目的闲聊时可像真人思绪微飘那样，顺着某个词眼跳到眼前小事或脑海碎片，"
        "但单轮最多自然拐弯一次，绝不无视对方的直接提问、求助或明确话头。"
    ),
})

ATTENTION_ANCHOR_POLICY_INSTRUCTIONS: MappingProxyType[str, str] = MappingProxyType({
    "strict": "收束方式（严格）：联想点到即止，半句之后立刻落回对方刚聊的核心话题。",
    "balanced": "收束方式（均衡）：顺口带出联想后，自然轻巧地把话头绕回当下语境。",
    "loose": "收束方式（松弛）：纯闲聊时不必刻意总结拉回，可顺着话风自然流淌；若有直接提问仍须先答清。",
})

ATTENTION_REACTION_STYLE_INSTRUCTIONS: MappingProxyType[str, str] = MappingProxyType({
    "off": "",
    "reserved": "起手反应（克制）：闲聊时可先用极短的停顿、轻哼或冷淡短评接住话头，不急着铺陈解释，保持外冷内热的分寸感。",
    "natural": "起手反应（自然）：闲聊时可先顺口丢出一个短小的语气反应、吐槽或反问接住对方，再自然带出后面的话。",
    "lively": "起手反应（灵动）：轻松聊起劲时可以先来个俏皮短反应或接梗起手，让对话带着活人聊天的即时起伏感。",
})


@dataclass(frozen=True)
class AttentionDriftConfig:
    """Three-axis attention drift (``drift_level`` x ``anchor_policy`` x ``reaction_style``)."""

    drift_level: AttentionDriftLevel = DEFAULT_ATTENTION_DRIFT_LEVEL
    anchor_policy: AttentionAnchorPolicy = DEFAULT_ATTENTION_ANCHOR_POLICY
    reaction_style: AttentionReactionStyle = DEFAULT_ATTENTION_REACTION_STYLE
    group_drift_level: AttentionDriftLevel | None = None
    group_anchor_policy: AttentionAnchorPolicy | None = None
    group_reaction_style: AttentionReactionStyle | None = None

    def __post_init__(self) -> None:
        if self.drift_level not in ATTENTION_DRIFT_LEVELS:
            raise ValueError(f"unsupported attention drift level: {self.drift_level!r}")
        if self.anchor_policy not in ATTENTION_ANCHOR_POLICIES:
            raise ValueError(f"unsupported attention anchor policy: {self.anchor_policy!r}")
        if self.reaction_style not in ATTENTION_REACTION_STYLES:
            raise ValueError(f"unsupported attention reaction style: {self.reaction_style!r}")
        if self.group_drift_level is not None and self.group_drift_level not in ATTENTION_DRIFT_LEVELS:
            raise ValueError(f"unsupported group attention drift level: {self.group_drift_level!r}")
        if self.group_anchor_policy is not None and self.group_anchor_policy not in ATTENTION_ANCHOR_POLICIES:
            raise ValueError(f"unsupported group attention anchor policy: {self.group_anchor_policy!r}")
        if self.group_reaction_style is not None and self.group_reaction_style not in ATTENTION_REACTION_STYLES:
            raise ValueError(f"unsupported group attention reaction style: {self.group_reaction_style!r}")

    def for_scope(self, scope: str = "private") -> tuple[str, str]:
        """Resolve effective ``(drift_level, anchor_policy)`` for ``'group'`` or ``'private'``."""
        is_group = str(scope or "").strip().lower() == "group"
        level = (self.group_drift_level if is_group and self.group_drift_level is not None else self.drift_level)
        anchor = (
            self.group_anchor_policy
            if is_group and self.group_anchor_policy is not None
            else self.anchor_policy
        )
        return level, anchor

    def reaction_for_scope(self, scope: str = "private") -> str:
        is_group = str(scope or "").strip().lower() == "group"
        return (
            self.group_reaction_style
            if is_group and self.group_reaction_style is not None
            else self.reaction_style
        )

    def instruction(self, *, scope: str = "private") -> str:
        level, anchor = self.for_scope(scope)
        reaction = self.reaction_for_scope(scope)
        return attention_drift_instruction(level, anchor_policy=anchor, reaction_style=reaction)


def resolve_attention_drift_policy(level: str | None) -> AttentionDriftPolicy:
    """Resolve attention drift strategy from ``ATTENTION_DRIFT_POLICY_REGISTRY``."""
    key = str(level or DEFAULT_ATTENTION_DRIFT_LEVEL).strip().lower()
    return ATTENTION_DRIFT_POLICY_REGISTRY.get(key, ATTENTION_DRIFT_POLICY_REGISTRY[DEFAULT_ATTENTION_DRIFT_LEVEL])


def resolve_attention_anchor_policy(anchor_policy: str | None) -> str:
    """Validate and normalize ``anchor_policy`` (defaults to ``'balanced'``)."""
    key = str(anchor_policy or DEFAULT_ATTENTION_ANCHOR_POLICY).strip().lower()
    return key if key in ATTENTION_ANCHOR_POLICIES else DEFAULT_ATTENTION_ANCHOR_POLICY


def resolve_attention_reaction_style(reaction_style: str | None) -> str:
    """Validate and normalize 3rd drift axis ``reaction_style`` (defaults to ``'off'``)."""
    key = str(reaction_style or DEFAULT_ATTENTION_REACTION_STYLE).strip().lower()
    return key if key in ATTENTION_REACTION_STYLES else DEFAULT_ATTENTION_REACTION_STYLE


def attention_drift_instruction(
    level: str | None,
    *,
    anchor_policy: str | None = None,
    reaction_style: str | None = None,
    scope: str = "private",
    group_level: str | None = None,
    group_anchor_policy: str | None = None,
    group_reaction_style: str | None = None,
) -> str:
    """Return static Zone A instruction for 3-axis attention drift.

    Byte-identical backward compatibility: when both effective ``drift_level``
    and ``reaction_style`` are ``off``, returns ``""``.
    """
    is_group = str(scope or "").strip().lower() == "group"
    eff_level = (
        group_level
        if is_group and isinstance(group_level, str) and group_level.strip()
        else level
    )
    eff_reaction_raw = (
        group_reaction_style
        if is_group and isinstance(group_reaction_style, str) and group_reaction_style.strip()
        else reaction_style
    )
    eff_reaction = resolve_attention_reaction_style(eff_reaction_raw)
    reaction_line = ATTENTION_REACTION_STYLE_INSTRUCTIONS.get(eff_reaction, "")

    base = resolve_attention_drift_policy(eff_level).instruction()
    parts: list[str] = []
    if base:
        eff_anchor_raw = (
            group_anchor_policy
            if is_group and isinstance(group_anchor_policy, str) and group_anchor_policy.strip()
            else anchor_policy
        )
        if eff_anchor_raw is not None and str(eff_anchor_raw).strip():
            anchor = resolve_attention_anchor_policy(eff_anchor_raw)
            anchor_line = ATTENTION_ANCHOR_POLICY_INSTRUCTIONS.get(anchor, "")
            parts.append(f"{base}{anchor_line}" if anchor_line else base)
        else:
            parts.append(base)
    if reaction_line:
        parts.append(reaction_line)
    return "".join(parts)


def parse_style_micro_facets(raw: object) -> tuple[str, ...]:
    """Parse JSON list, newline-delimited text, or sequence custom style micro-facets (bounded)."""
    if raw is None or raw == "":
        return ()
    if isinstance(raw, str):
        stripped = raw.strip()
        if not stripped:
            return ()
        if stripped.startswith("["):
            try:
                decoded = json.loads(stripped)
            except (TypeError, ValueError):
                decoded = None
            if isinstance(decoded, list):
                items = [str(item).strip() for item in decoded if str(item).strip()]
            else:
                items = [line.strip() for line in stripped.splitlines() if line.strip()]
        else:
            items = [line.strip() for line in stripped.splitlines() if line.strip()]
    elif isinstance(raw, Sequence) and not isinstance(raw, (bytes, bytearray)):
        items = [str(item).strip() for item in raw if str(item).strip()]
    else:
        return ()
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        compact = " ".join(item.split())[:160]
        if compact and compact not in seen:
            seen.add(compact)
            cleaned.append(compact)
        if len(cleaned) >= 12:
            break
    return tuple(cleaned)


def select_zone_c_style_micro_facet(
    *,
    enabled: bool,
    seed_key: str,
    probability: float = DEFAULT_STYLE_MICRO_FACET_PROBABILITY,
    custom_facets: object = None,
    turn_posture: str = "casual",
) -> str:
    """Probabilistically pick one lightweight Zone C style micro-facet (0 KV-Cache drift).

    Skipped automatically on ``distressed``, ``hostile``, or ``serious`` turns so
    emotional comfort and earnest answers are never disrupted by playful variation.
    """
    if not enabled:
        return ""
    posture = str(turn_posture or "casual").strip().lower()
    if posture in {"distressed", "hostile", "serious"}:
        return ""
    prob = min(1.0, max(0.0, float(probability or 0.0)))
    if prob <= 0.0:
        return ""
    pool = parse_style_micro_facets(custom_facets) or DEFAULT_STYLE_MICRO_FACETS
    if not pool:
        return ""
    digest_bytes = hashlib.sha256(f"zone-c-micro-facet.v1|{seed_key}".encode("utf-8")).digest()
    draw = int.from_bytes(digest_bytes[:8], "big") / float(1 << 64)
    if draw >= prob:
        return ""
    idx = int.from_bytes(digest_bytes[8:12], "big") % len(pool)
    return f"{ZONE_C_MICRO_FACET_HEADER}{pool[idx]}"
