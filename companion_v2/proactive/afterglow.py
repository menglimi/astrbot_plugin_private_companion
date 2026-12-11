"""Persona-adaptive unanswered afterglow & shared cache-prefix constants for proactive contacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from companion_v2.role_work.soul_compiled_card import SoulCompiledCard, coerce_soul_compiled_card
from .rhythm import sample


# Shared byte-identical system prefix across proactive.plan / proactive.compose / proactive.judge
# so KV prompt cache hit rate stays high (>=75-85%) across every proactive stage.
PROACTIVE_SHARED_TASK_PROMPT = (
    "保持原人格与稳定档案；按用户消息中的本轮任务指引（round_guidance）与已核验材料完成本次主动联系相关判断、写作或复核。"
)

PROACTIVE_SHARED_SYSTEM_INSTRUCTION = (
    "本轮属于同一角色的后台主动联系流程（规划、起草或发送前人格复核），严格保持当前角色人格、稳定档案、世界观与关系边界。"
    "本轮具体任务分工、联系目的、来源边界、回复表达要求与输出格式均位于用户消息的 round_guidance 中，请一并严格遵循。"
)

UNANSWERED_AFTERGLOW_INSTRUCTION = (
    "上一条主动消息隔了一阵还没有收到回音（unanswered_afterglow）。"
    "结合上一句和方才的聊天/拌嘴语境，顺着角色真实脾气自然回扣或带过——"
    "傲娇、黏人或鲜活型可配一次轻戳（本轮允许 poke_intent 时尤为自然），带着小脾气轻嗔反问或顺势接回刚才想找对方待会儿的话头；"
    "温和型可轻巧关心或柔和带过；高冷克制型保持留白或 skip。点到即止，不连环施压。"
)

_TRAIT_ACTIVE_THRESHOLD = 0.55


@dataclass(frozen=True)
class PersonaProactiveProfile:
    """Static persona-derived cadence profile for unanswered follow-ups & pre-poke."""

    style: str  # "expressive" | "warm" | "reserved"
    clingy: bool = False
    playful: bool = False
    tsundere: bool = False
    reserved: bool = False
    allows_unanswered_afterglow: bool = True
    prefers_pre_poke: bool = False
    afterglow_pre_poke_chance: float = 0.0


def analyze_persona_proactive_profile(
    role_instruction: str | None = None,
    *,
    soul_card: SoulCompiledCard | Mapping | None = None,
) -> PersonaProactiveProfile:
    """Derive a persona cadence profile from a compiled ``SoulCompiledCard``.

    Eliminates naive regex matching against raw persona text (which misclassified
    negated personas like "绝不傲娇，从不撒娇" as 72% clingy expressive). When no
    compiled card is provided, returns a safe neutral ``warm`` profile.
    """
    _ = role_instruction  # Kept for signature compatibility; compilation owns persona analysis.
    card = coerce_soul_compiled_card(soul_card) if soul_card is not None else None
    if card is None:
        return PersonaProactiveProfile(
            style="warm",
            allows_unanswered_afterglow=True,
            prefers_pre_poke=False,
            afterglow_pre_poke_chance=0.0,
        )
    clingy = card.clingy_score >= _TRAIT_ACTIVE_THRESHOLD
    tsundere = card.tsundere_score >= _TRAIT_ACTIVE_THRESHOLD
    playful = card.playful_score >= _TRAIT_ACTIVE_THRESHOLD
    reserved = card.proactive_style == "reserved" or (
        card.reserved_score >= _TRAIT_ACTIVE_THRESHOLD and not (clingy or tsundere or playful)
    )
    if card.proactive_style == "reserved" or (reserved and not (clingy or tsundere or playful)):
        return PersonaProactiveProfile(
            style="reserved",
            reserved=True,
            allows_unanswered_afterglow=False,
            prefers_pre_poke=False,
            afterglow_pre_poke_chance=0.0,
        )
    expressive = card.proactive_style == "expressive" or clingy or tsundere or playful
    if expressive:
        chance = 0.45 + (0.15 if clingy else 0.0) + (0.10 if playful or tsundere else 0.0)
        return PersonaProactiveProfile(
            style="expressive",
            clingy=clingy,
            playful=playful,
            tsundere=tsundere,
            reserved=reserved,
            allows_unanswered_afterglow=True,
            prefers_pre_poke=True,
            afterglow_pre_poke_chance=min(0.72, chance),
        )
    return PersonaProactiveProfile(
        style="warm",
        allows_unanswered_afterglow=True,
        prefers_pre_poke=False,
        afterglow_pre_poke_chance=0.0,
    )


def is_unanswered_afterglow(origin: object) -> bool:
    """True when a proactive opportunity is a persona-adaptive unanswered afterglow follow-up."""
    if not isinstance(origin, Mapping):
        return False
    if origin.get("unanswered_afterglow") is True:
        return True
    followup = origin.get("followup_event")
    return isinstance(followup, Mapping) and followup.get("afterglow") is True


def should_decoupled_pre_poke(
    profile: PersonaProactiveProfile,
    *,
    contact_seed: str,
    afterglow: bool,
) -> bool:
    """Deterministic seeded check for optional decoupled pre-poke on expressive afterglow."""
    if not afterglow or not profile.prefers_pre_poke or profile.afterglow_pre_poke_chance <= 0:
        return False
    return sample([contact_seed, "afterglow-pre-poke"]) < profile.afterglow_pre_poke_chance
