"""Unified context budget registry separating user policy from immutable hard caps.

This module is the single source of truth for all 12 background context modules:
1. sent_history              - Confirmed proactive & reminder history in private chat
2. life_context              - Role activities, reading receipts, diary and dream records
3. memory_context            - Private long-term and core memory injection
4. proactive_history         - Proactive contact history and two-stage plan/write slices
5. private_reply_context     - Pre-input / post-input private message timing timeline
6. relationship_context      - Adopted subjective relationship interpretations
7. growth_context            - Role skills, long-term goals and qualitative progress
8. self_review_context       - Accepted short-term self-review expression guidance
9. open_items_context        - Active participant open loops
10. awareness_context        - Audience-filtered cross-window presence
11. proactive_inspirations   - Confirmed proactive inspiration & news provenance list
12. state_maintenance_budget - Background state dialogue lookback & humanized expression caps

Every budget resolves ``effective = min(configured, hard_cap)`` (further bounded by
any parent cross-field budget such as ``life_max_chars`` or ``generation_history_limit``),
keeping user strategy strictly separated from immutable program safety ceilings.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


# ---------------------------------------------------------------------------
# Immutable program safety ceilings (hard caps)
# ---------------------------------------------------------------------------
HARD_CAP_SENT_HISTORY_ROUNDS = 64
HARD_CAP_SENT_HISTORY_CHARS = 8192
HARD_CAP_SENT_HISTORY_LOOKBACK_HOURS = 720

HARD_CAP_LIFE_ACTIVITIES = 6
HARD_CAP_LIFE_JOURNALS_PER_KIND = 4
HARD_CAP_LIFE_JOURNALS_TOTAL = 8
HARD_CAP_LIFE_MAX_CHARS = 12000
HARD_CAP_LIFE_LOOKBACK_DAYS = 365

HARD_CAP_MEMORY_CONTEXT_ITEMS = 16
HARD_CAP_MEMORY_CONTEXT_CHARS = 24000
HARD_CAP_MEMORY_CORE_ITEMS = 16
HARD_CAP_MEMORY_CORE_CHARS = 24000

HARD_CAP_PROACTIVE_HISTORY_ROUNDS = 64
HARD_CAP_PROACTIVE_HISTORY_CHARS = 8192
HARD_CAP_PROACTIVE_PLAN_ITEMS = 24
HARD_CAP_PROACTIVE_WRITE_ITEMS = 24

HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS = 24
HARD_CAP_PRIVATE_REPLY_AFTER_TURNS = 12
HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS = 3600
HARD_CAP_PRIVATE_REPLY_AFTER_CHARS = 1800

HARD_CAP_RELATIONSHIP_ITEMS = 8
HARD_CAP_RELATIONSHIP_CHARS = 8192

HARD_CAP_GROWTH_ITEMS = 8
HARD_CAP_GROWTH_CHARS = 10000

HARD_CAP_SELF_REVIEW_ITEMS = 6
HARD_CAP_SELF_REVIEW_CHARS = 4000

HARD_CAP_OPEN_ITEMS = 3
HARD_CAP_OPEN_ITEMS_CHARS = 8192

HARD_CAP_AWARENESS_ITEMS = 8
HARD_CAP_AWARENESS_CHARS = 4096

HARD_CAP_INSPIRATIONS_ITEMS = 8
HARD_CAP_INSPIRATIONS_CHARS = 8192

HARD_CAP_STATE_DIALOGUE_LOOKBACK_DAYS = 14
HARD_CAP_STATE_DIALOGUE_ITEMS = 64
HARD_CAP_STATE_DIALOGUE_CHARS = 20000
HARD_CAP_HUMANIZED_FACETS = 8
HARD_CAP_HUMANIZED_CHARS = 1200


def _setting_jump(group: str, section: str, field: str, *, label: str = "") -> dict[str, str]:
    return {
        "kind": "setting",
        "group": group,
        "section": section,
        "field": field,
        "label": label or f"{group}.{field}",
    }


def _coerce_int(value: Any, default: int) -> int:
    if type(value) is int:
        return value
    if type(value) is bool or value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


@dataclass(frozen=True)
class BudgetResolution:
    """Resolved budget entry separating user-configured policy from program hard cap."""

    field_id: str
    module_id: str
    key: str
    label: str
    unit: str
    configured: int
    minimum: int
    hard_cap: int
    effective: int
    clamped: bool = False
    clamp_reason: str = ""
    clamp_reason_label: str = ""
    parent_cap: int | None = None
    zero_semantics: str = "disabled"
    jump_target: dict[str, str] | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "field_id": self.field_id,
            "module_id": self.module_id,
            "key": self.key,
            "label": self.label,
            "unit": self.unit,
            "configured": self.configured,
            "minimum": self.minimum,
            "hard_cap": self.hard_cap,
            "effective": self.effective,
            "clamped": self.clamped,
            "clamp_reason": self.clamp_reason,
            "clamp_reason_label": self.clamp_reason_label,
            "zero_semantics": self.zero_semantics,
        }
        if self.parent_cap is not None:
            payload["parent_cap"] = self.parent_cap
        if self.jump_target is not None:
            payload["jump_target"] = dict(self.jump_target)
        return payload


def resolve_budget_value(
    configured: Any,
    *,
    hard_cap: int,
    minimum: int = 0,
    default: int | None = None,
    parent_cap: int | None = None,
    parent_label: str = "",
    zero_means_auto_value: int | None = None,
    zero_semantics: str = "disabled",
    field_id: str = "",
    module_id: str = "",
    key: str = "",
    label: str = "",
    unit: str = "",
    jump_target: dict[str, str] | None = None,
) -> BudgetResolution:
    """Resolve one budget value with explicit separation of policy vs hard cap.

    Guarantees ``minimum <= effective <= hard_cap`` (and ``<= parent_cap`` when
    a parent budget is stricter), while preserving the caller's ``configured``
    number and recording an explicit ``clamp_reason`` whenever converging.
    """
    fallback = hard_cap if default is None else default
    raw = _coerce_int(configured, fallback)

    if zero_means_auto_value is not None and raw == 0:
        auto_eff = max(minimum, min(hard_cap, int(zero_means_auto_value)))
        return BudgetResolution(
            field_id=field_id,
            module_id=module_id,
            key=key,
            label=label,
            unit=unit,
            configured=0,
            minimum=minimum,
            hard_cap=hard_cap,
            effective=auto_eff,
            clamped=False,
            clamp_reason="",
            clamp_reason_label="",
            parent_cap=parent_cap,
            zero_semantics="auto_band",
            jump_target=jump_target,
        )

    effective = raw
    clamped = False
    clamp_reason = ""
    clamp_reason_label = ""

    if effective < minimum:
        effective = minimum
        clamped = True
        clamp_reason = "min_bound"
        clamp_reason_label = f"低于最小允许值 {minimum}{unit}，已安全收敛为 {minimum}{unit}"
    elif effective > hard_cap:
        effective = hard_cap
        clamped = True
        clamp_reason = "hard_cap"
        clamp_reason_label = f"超出程序安全上限 {hard_cap}{unit}，已自动收敛至安全上限"

    if parent_cap is not None and parent_cap >= minimum and effective > parent_cap:
        effective = parent_cap
        clamped = True
        clamp_reason = "parent_budget"
        if parent_label:
            clamp_reason_label = f"受「{parent_label}」({parent_cap}{unit}) 约束，实际按较小值生效"
        else:
            clamp_reason_label = f"受上级总预算 ({parent_cap}{unit}) 约束，实际按较小值生效"

    return BudgetResolution(
        field_id=field_id,
        module_id=module_id,
        key=key,
        label=label,
        unit=unit,
        configured=raw,
        minimum=minimum,
        hard_cap=hard_cap,
        effective=effective,
        clamped=clamped,
        clamp_reason=clamp_reason,
        clamp_reason_label=clamp_reason_label,
        parent_cap=parent_cap,
        zero_semantics=zero_semantics,
        jump_target=jump_target,
    )


def clamp_budget(configured: Any, *, hard_cap: int, minimum: int = 0, default: int | None = None) -> int:
    """Fast runtime helper returning strictly bounded ``effective`` integer."""
    return resolve_budget_value(configured, hard_cap=hard_cap, minimum=minimum, default=default).effective


@dataclass(frozen=True)
class BudgetModuleSummary:
    """One of the 12 configurable background context modules."""

    module_id: str
    label: str
    group: str
    description: str
    jump_target: dict[str, str]
    items: tuple[BudgetResolution, ...]

    def item(self, key: str) -> BudgetResolution:
        for entry in self.items:
            if entry.key == key:
                return entry
        raise KeyError(f"Unknown budget key {key!r} in module {self.module_id!r}")

    def to_dict(self) -> dict[str, Any]:
        scope_labels = {
            "conversation.perception": "私聊感知",
            "memory": "私聊记忆",
            "proactive.contact": "主动联系",
            "role.state": "角色状态",
        }
        serialized = [item.to_dict() for item in self.items]
        return {
            "module_id": self.module_id,
            "label": self.label,
            "group": self.group,
            "scope_label": scope_labels.get(self.group, self.group),
            "description": self.description,
            "jump_target": dict(self.jump_target),
            "clamped_count": sum(1 for item in self.items if item.clamped),
            "items": serialized,
            "entries": serialized,
        }


MODULE_ORDER = (
    "sent_history",
    "life_context",
    "memory_context",
    "proactive_history",
    "private_reply_context",
    "relationship_context",
    "growth_context",
    "self_review_context",
    "open_items_context",
    "awareness_context",
    "proactive_inspirations",
    "state_maintenance",
)


def _humanized_band_defaults(intensity: Any) -> tuple[str, int, int]:
    from companion_v2.role_work.state import humanized

    band = humanized.band_of(intensity if type(intensity) is int else 50)
    facets, chars = humanized.budget(band)
    return band, facets, chars


@dataclass(frozen=True)
class ContextBudgetConfig:
    """Resolved, immutable snapshot of all 12 background context module budgets."""

    modules: tuple[BudgetModuleSummary, ...]

    def module(self, module_id: str) -> BudgetModuleSummary:
        for item in self.modules:
            if item.module_id == module_id:
                return item
        raise KeyError(f"Unknown context budget module: {module_id!r}")

    def item(self, module_id: str, key: str) -> BudgetResolution:
        return self.module(module_id).item(key)

    @property
    def module_ids(self) -> tuple[str, ...]:
        return tuple(item.module_id for item in self.modules)

    @property
    def by_field_id(self) -> dict[str, BudgetResolution]:
        return {entry.field_id: entry for mod in self.modules for entry in mod.items if entry.field_id}

    @property
    def clamped_items(self) -> tuple[BudgetResolution, ...]:
        return tuple(entry for mod in self.modules for entry in mod.items if entry.clamped)

    def to_payload(self) -> dict[str, Any]:
        return {
            "module_count": len(self.modules),
            "entry_count": sum(len(mod.items) for mod in self.modules),
            "clamped_count": len(self.clamped_items),
            "modules": [mod.to_dict() for mod in self.modules],
        }

    @classmethod
    def from_settings(
        cls,
        *,
        perception: Mapping[str, Any] | None = None,
        proactive: Mapping[str, Any] | None = None,
        state: Mapping[str, Any] | None = None,
        memory: Mapping[str, Any] | None = None,
    ) -> ContextBudgetConfig:
        p = perception if isinstance(perception, Mapping) else {}
        c = proactive if isinstance(proactive, Mapping) else {}
        s = state if isinstance(state, Mapping) else {}
        m = memory if isinstance(memory, Mapping) else {}

        def _p(key: str, label: str, unit: str, default: int, hard_cap: int, *,
               module_id: str, parent_cap: int | None = None, parent_label: str = "",
               zero_semantics: str = "disabled") -> BudgetResolution:
            return resolve_budget_value(
                p.get(key, default),
                hard_cap=hard_cap,
                minimum=0,
                default=default,
                parent_cap=parent_cap,
                parent_label=parent_label,
                zero_semantics=zero_semantics,
                field_id=f"conversation.perception.{key}",
                module_id=module_id,
                key=key,
                label=label,
                unit=unit,
                jump_target=_setting_jump("conversation.perception", "model", key),
            )

        # 1. sent_history
        sent_history = BudgetModuleSummary(
            module_id="sent_history",
            label="已送达主动消息",
            group="conversation.perception",
            description="私聊中自动带入的已确认送达主动消息与提醒回执预算。",
            jump_target=_setting_jump("conversation.perception", "model", "sent_history_round_limit"),
            items=(
                _p("sent_history_round_limit", "已送达主动消息轮数", "轮", 8, HARD_CAP_SENT_HISTORY_ROUNDS,
                   module_id="sent_history"),
                _p("sent_history_max_chars", "已送达主动消息字数", "字", 3200, HARD_CAP_SENT_HISTORY_CHARS,
                   module_id="sent_history"),
                _p("sent_history_lookback_hours", "已送达主动消息回看时长", "小时", 0,
                   HARD_CAP_SENT_HISTORY_LOOKBACK_HOURS, module_id="sent_history", zero_semantics="unlimited"),
            ),
        )

        # 2. life_context
        life_total_chars = _p("life_max_chars", "生活记录总字符数", "字", HARD_CAP_LIFE_MAX_CHARS,
                              HARD_CAP_LIFE_MAX_CHARS, module_id="life_context")
        life_journal_total = _p("life_journal_limit", "日记与梦境合计条数", "条", 4,
                                HARD_CAP_LIFE_JOURNALS_TOTAL, module_id="life_context")
        life_context = BudgetModuleSummary(
            module_id="life_context",
            label="角色生活（活动/日记/梦境）",
            group="conversation.perception",
            description="私聊注入的角色近期活动、阅读进度、日记与梦境取量预算。",
            jump_target=_setting_jump("conversation.perception", "model", "life_max_chars"),
            items=(
                _p("life_activity_limit", "生活活动条数", "条", HARD_CAP_LIFE_ACTIVITIES,
                   HARD_CAP_LIFE_ACTIVITIES, module_id="life_context"),
                _p("life_diary_limit", "日记条数", "条", HARD_CAP_LIFE_JOURNALS_PER_KIND,
                   HARD_CAP_LIFE_JOURNALS_PER_KIND, module_id="life_context",
                   parent_cap=life_journal_total.effective, parent_label="日记与梦境合计条数"),
                _p("life_dream_limit", "梦境条数", "条", HARD_CAP_LIFE_JOURNALS_PER_KIND,
                   HARD_CAP_LIFE_JOURNALS_PER_KIND, module_id="life_context",
                   parent_cap=life_journal_total.effective, parent_label="日记与梦境合计条数"),
                life_journal_total,
                life_total_chars,
                _p("life_activity_max_chars", "生活活动字符数", "字", HARD_CAP_LIFE_MAX_CHARS,
                   HARD_CAP_LIFE_MAX_CHARS, module_id="life_context",
                   parent_cap=life_total_chars.effective, parent_label="生活记录总字符数"),
                _p("life_diary_max_chars", "日记字符数", "字", HARD_CAP_LIFE_MAX_CHARS,
                   HARD_CAP_LIFE_MAX_CHARS, module_id="life_context",
                   parent_cap=life_total_chars.effective, parent_label="生活记录总字符数"),
                _p("life_dream_max_chars", "梦境字符数", "字", HARD_CAP_LIFE_MAX_CHARS,
                   HARD_CAP_LIFE_MAX_CHARS, module_id="life_context",
                   parent_cap=life_total_chars.effective, parent_label="生活记录总字符数"),
                _p("life_activity_lookback_days", "生活活动回看天数", "天", 0,
                   HARD_CAP_LIFE_LOOKBACK_DAYS, module_id="life_context", zero_semantics="unlimited"),
                _p("life_diary_lookback_days", "日记回看天数", "天", 0,
                   HARD_CAP_LIFE_LOOKBACK_DAYS, module_id="life_context", zero_semantics="unlimited"),
                _p("life_dream_lookback_days", "梦境回看天数", "天", 0,
                   HARD_CAP_LIFE_LOOKBACK_DAYS, module_id="life_context", zero_semantics="unlimited"),
            ),
        )

        # 3. memory_context
        memory_context = BudgetModuleSummary(
            module_id="memory_context",
            label="私聊长期与核心记忆",
            group="memory",
            description="内置私聊记忆单轮召回条数、字符预算与常驻核心记忆预算。",
            jump_target=_setting_jump("memory", "retrieval", "context_items"),
            items=(
                resolve_budget_value(
                    m.get("context_items", 8), hard_cap=HARD_CAP_MEMORY_CONTEXT_ITEMS, minimum=0, default=8,
                    field_id="memory.context_items", module_id="memory_context", key="context_items",
                    label="自动召回记忆条数", unit="条",
                    jump_target=_setting_jump("memory", "retrieval", "context_items"),
                ),
                resolve_budget_value(
                    m.get("context_chars", 6000), hard_cap=HARD_CAP_MEMORY_CONTEXT_CHARS, minimum=256, default=6000,
                    field_id="memory.context_chars", module_id="memory_context", key="context_chars",
                    label="自动召回记忆字数", unit="字", zero_semantics="bounded",
                    jump_target=_setting_jump("memory", "retrieval", "context_chars"),
                ),
                resolve_budget_value(
                    m.get("core_items", 6), hard_cap=HARD_CAP_MEMORY_CORE_ITEMS, minimum=0, default=6,
                    field_id="memory.core_items", module_id="memory_context", key="core_items",
                    label="常驻核心记忆条数", unit="条",
                    jump_target=_setting_jump("memory", "retrieval", "core_items"),
                ),
                resolve_budget_value(
                    m.get("core_chars", 4000), hard_cap=HARD_CAP_MEMORY_CORE_CHARS, minimum=256, default=4000,
                    field_id="memory.core_chars", module_id="memory_context", key="core_chars",
                    label="常驻核心记忆字数", unit="字", zero_semantics="bounded",
                    jump_target=_setting_jump("memory", "retrieval", "core_chars"),
                ),
            ),
        )

        # 4. proactive_history (including two-stage planning & writing slices)
        proactive_rounds = resolve_budget_value(
            c.get("generation_history_limit", 8),
            hard_cap=HARD_CAP_PROACTIVE_HISTORY_ROUNDS, minimum=0, default=8,
            field_id="proactive.contact.generation_history_limit",
            module_id="proactive_history", key="generation_history_limit",
            label="主动联系近期对话轮数", unit="轮",
            jump_target=_setting_jump("proactive.contact", "context", "generation_history_limit"),
        )
        proactive_chars = resolve_budget_value(
            c.get("history_max_chars", HARD_CAP_PROACTIVE_HISTORY_CHARS),
            hard_cap=HARD_CAP_PROACTIVE_HISTORY_CHARS, minimum=0, default=HARD_CAP_PROACTIVE_HISTORY_CHARS,
            field_id="proactive.contact.history_max_chars",
            module_id="proactive_history", key="history_max_chars",
            label="主动联系历史字数上限", unit="字",
            jump_target=_setting_jump("proactive.contact", "context", "history_max_chars"),
        )
        proactive_history = BudgetModuleSummary(
            module_id="proactive_history",
            label="主动联系与两阶段历史裁剪",
            group="proactive.contact",
            description="控制主动联系单阶段/双阶段（规划与写作）读取的近期对话与历史材料预算。",
            jump_target=_setting_jump("proactive.contact", "context", "planning_history_material_limit"),
            items=(
                proactive_rounds,
                proactive_chars,
                resolve_budget_value(
                    c.get("planning_history_material_limit", 3),
                    hard_cap=HARD_CAP_PROACTIVE_PLAN_ITEMS, minimum=0, default=3,
                    parent_cap=proactive_rounds.effective if proactive_rounds.effective == 0 else None,
                    parent_label="主动联系近期对话轮数",
                    field_id="proactive.contact.planning_history_material_limit",
                    module_id="proactive_history", key="planning_history_material_limit",
                    label="双阶段规划历史材料", unit="项",
                    jump_target=_setting_jump("proactive.contact", "context", "planning_history_material_limit"),
                ),
                resolve_budget_value(
                    c.get("writing_history_material_limit", 5),
                    hard_cap=HARD_CAP_PROACTIVE_WRITE_ITEMS, minimum=0, default=5,
                    parent_cap=proactive_rounds.effective if proactive_rounds.effective == 0 else None,
                    parent_label="主动联系近期对话轮数",
                    field_id="proactive.contact.writing_history_material_limit",
                    module_id="proactive_history", key="writing_history_material_limit",
                    label="双阶段写作历史材料", unit="项",
                    jump_target=_setting_jump("proactive.contact", "context", "writing_history_material_limit"),
                ),
            ),
        )

        # 5. private_reply_context
        private_reply_context = BudgetModuleSummary(
            module_id="private_reply_context",
            label="私聊前后时序上下文",
            group="conversation.perception",
            description="控制输入前/输入后私聊时序回溯的逻辑轮数与字数上限。",
            jump_target=_setting_jump("conversation.perception", "model", "private_reply_before_turns"),
            items=(
                _p("private_reply_before_turns", "输入前私聊时序轮数", "轮",
                   HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS, HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS,
                   module_id="private_reply_context"),
                _p("private_reply_after_turns", "输入后私聊时序轮数", "轮",
                   HARD_CAP_PRIVATE_REPLY_AFTER_TURNS, HARD_CAP_PRIVATE_REPLY_AFTER_TURNS,
                   module_id="private_reply_context"),
                _p("private_reply_before_chars", "输入前私聊历史字数", "字",
                   HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS, HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS,
                   module_id="private_reply_context"),
                _p("private_reply_after_chars", "输入后私聊历史字数", "字",
                   HARD_CAP_PRIVATE_REPLY_AFTER_CHARS, HARD_CAP_PRIVATE_REPLY_AFTER_CHARS,
                   module_id="private_reply_context"),
            ),
        )

        # 6. relationship_context
        relationship_context = BudgetModuleSummary(
            module_id="relationship_context",
            label="主观关系理解",
            group="conversation.perception",
            description="经审阅采用的主观相处理解注入条数与字符上限。",
            jump_target=_setting_jump("conversation.perception", "model", "relationship_context_limit"),
            items=(
                _p("relationship_context_limit", "关系理解条数", "条",
                   HARD_CAP_RELATIONSHIP_ITEMS, HARD_CAP_RELATIONSHIP_ITEMS,
                   module_id="relationship_context"),
                _p("relationship_context_max_chars", "关系理解字符数", "字",
                   HARD_CAP_RELATIONSHIP_CHARS, HARD_CAP_RELATIONSHIP_CHARS,
                   module_id="relationship_context"),
            ),
        )

        # 7. growth_context
        growth_context = BudgetModuleSummary(
            module_id="growth_context",
            label="角色成长与技能",
            group="conversation.perception",
            description="人类确认的角色技能、长期目标与进展注入预算。",
            jump_target=_setting_jump("conversation.perception", "model", "growth_context_limit"),
            items=(
                _p("growth_context_limit", "成长材料条数", "条",
                   HARD_CAP_GROWTH_ITEMS, HARD_CAP_GROWTH_ITEMS, module_id="growth_context"),
                _p("growth_context_max_chars", "成长材料字符数", "字",
                   HARD_CAP_GROWTH_CHARS, HARD_CAP_GROWTH_CHARS, module_id="growth_context"),
            ),
        )

        # 8. self_review_context
        self_review_context = BudgetModuleSummary(
            module_id="self_review_context",
            label="角色自我提醒",
            group="conversation.perception",
            description="角色近期采纳的短期表达改进建议注入预算。",
            jump_target=_setting_jump("conversation.perception", "model", "self_review_context_limit"),
            items=(
                _p("self_review_context_limit", "自我提醒条数", "条",
                   HARD_CAP_SELF_REVIEW_ITEMS, HARD_CAP_SELF_REVIEW_ITEMS, module_id="self_review_context"),
                _p("self_review_context_max_chars", "自我提醒字符数", "字",
                   HARD_CAP_SELF_REVIEW_CHARS, HARD_CAP_SELF_REVIEW_CHARS, module_id="self_review_context"),
            ),
        )

        # 9. open_items_context
        open_items_context = BudgetModuleSummary(
            module_id="open_items_context",
            label="当前未完成事项",
            group="conversation.perception",
            description="当前私聊参与者保存的未完话头注入条数与字符预算。",
            jump_target=_setting_jump("conversation.perception", "model", "open_items_context_limit"),
            items=(
                _p("open_items_context_limit", "未完成事项条数", "条",
                   HARD_CAP_OPEN_ITEMS, HARD_CAP_OPEN_ITEMS, module_id="open_items_context"),
                _p("open_items_context_max_chars", "未完成事项字符数", "字",
                   HARD_CAP_OPEN_ITEMS_CHARS, HARD_CAP_OPEN_ITEMS_CHARS, module_id="open_items_context"),
            ),
        )

        # 10. awareness_context
        awareness_context = BudgetModuleSummary(
            module_id="awareness_context",
            label="跨窗口近况感知",
            group="conversation.perception",
            description="同一角色在群聊/一起房间等其他窗口的脱敏近况注入预算。",
            jump_target=_setting_jump("conversation.perception", "model", "awareness_context_limit"),
            items=(
                _p("awareness_context_limit", "跨窗口近况条数", "条",
                   HARD_CAP_AWARENESS_ITEMS, HARD_CAP_AWARENESS_ITEMS, module_id="awareness_context"),
                _p("awareness_context_max_chars", "跨窗口近况字符数", "字",
                   HARD_CAP_AWARENESS_CHARS, HARD_CAP_AWARENESS_CHARS, module_id="awareness_context"),
            ),
        )

        # 11. proactive_inspirations
        proactive_inspirations = BudgetModuleSummary(
            module_id="proactive_inspirations",
            label="本窗口主动灵感清单",
            group="conversation.perception",
            description="近期已确认分享的主动灵感与新闻出处回溯预算。",
            jump_target=_setting_jump("conversation.perception", "model", "inspirations_context_limit"),
            items=(
                _p("inspirations_context_limit", "主动灵感条数", "条",
                   HARD_CAP_INSPIRATIONS_ITEMS, HARD_CAP_INSPIRATIONS_ITEMS,
                   module_id="proactive_inspirations"),
                _p("inspirations_context_max_chars", "主动灵感字符数", "字",
                   HARD_CAP_INSPIRATIONS_CHARS, HARD_CAP_INSPIRATIONS_CHARS,
                   module_id="proactive_inspirations"),
            ),
        )

        # 12. state_maintenance (dialogue lookback + humanized state expression budgets)
        _band, band_facets, band_chars = _humanized_band_defaults(s.get("humanized_state_intensity", 50))
        state_maintenance = BudgetModuleSummary(
            module_id="state_maintenance",
            label="状态维护对话回看与表达档位",
            group="role.state",
            description="后台状态维护回看的对话范围与字符上限，以及前台拟人状态表达的侧面数与字数上限。",
            jump_target=_setting_jump("role.state", "home", "maintenance_dialogue_limit"),
            items=(
                resolve_budget_value(
                    s.get("maintenance_dialogue_lookback_days", 3),
                    hard_cap=HARD_CAP_STATE_DIALOGUE_LOOKBACK_DAYS, minimum=1, default=3,
                    zero_semantics="bounded",
                    field_id="role.state.maintenance_dialogue_lookback_days",
                    module_id="state_maintenance", key="maintenance_dialogue_lookback_days",
                    label="状态维护对话回看天数", unit="天",
                    jump_target=_setting_jump("role.state", "home", "maintenance_dialogue_lookback_days"),
                ),
                resolve_budget_value(
                    s.get("maintenance_dialogue_limit", 32),
                    hard_cap=HARD_CAP_STATE_DIALOGUE_ITEMS, minimum=0, default=32,
                    field_id="role.state.maintenance_dialogue_limit",
                    module_id="state_maintenance", key="maintenance_dialogue_limit",
                    label="状态维护对话条数", unit="条",
                    jump_target=_setting_jump("role.state", "home", "maintenance_dialogue_limit"),
                ),
                resolve_budget_value(
                    s.get("maintenance_dialogue_max_chars", 10000),
                    hard_cap=HARD_CAP_STATE_DIALOGUE_CHARS, minimum=0, default=10000,
                    field_id="role.state.maintenance_dialogue_max_chars",
                    module_id="state_maintenance", key="maintenance_dialogue_max_chars",
                    label="状态维护对话字符数", unit="字",
                    jump_target=_setting_jump("role.state", "home", "maintenance_dialogue_max_chars"),
                ),
                resolve_budget_value(
                    s.get("humanized_state_max_facets", 0),
                    hard_cap=HARD_CAP_HUMANIZED_FACETS, minimum=0, default=0,
                    zero_means_auto_value=band_facets, zero_semantics="auto_band",
                    field_id="role.state.humanized_state_max_facets",
                    module_id="state_maintenance", key="humanized_state_max_facets",
                    label="状态表达侧面数上限", unit="项",
                    jump_target=_setting_jump("role.state", "intensity", "humanized_state_max_facets"),
                ),
                resolve_budget_value(
                    s.get("humanized_state_max_chars", 0),
                    hard_cap=HARD_CAP_HUMANIZED_CHARS, minimum=0, default=0,
                    zero_means_auto_value=band_chars, zero_semantics="auto_band",
                    field_id="role.state.humanized_state_max_chars",
                    module_id="state_maintenance", key="humanized_state_max_chars",
                    label="状态表达字数上限", unit="字",
                    jump_target=_setting_jump("role.state", "intensity", "humanized_state_max_chars"),
                ),
            ),
        )

        return cls(modules=(
            sent_history,
            life_context,
            memory_context,
            proactive_history,
            private_reply_context,
            relationship_context,
            growth_context,
            self_review_context,
            open_items_context,
            awareness_context,
            proactive_inspirations,
            state_maintenance,
        ))


__all__ = [
    "BudgetModuleSummary",
    "BudgetResolution",
    "ContextBudgetConfig",
    "HARD_CAP_AWARENESS_CHARS",
    "HARD_CAP_AWARENESS_ITEMS",
    "HARD_CAP_GROWTH_CHARS",
    "HARD_CAP_GROWTH_ITEMS",
    "HARD_CAP_HUMANIZED_CHARS",
    "HARD_CAP_HUMANIZED_FACETS",
    "HARD_CAP_INSPIRATIONS_CHARS",
    "HARD_CAP_INSPIRATIONS_ITEMS",
    "HARD_CAP_LIFE_ACTIVITIES",
    "HARD_CAP_LIFE_JOURNALS_PER_KIND",
    "HARD_CAP_LIFE_JOURNALS_TOTAL",
    "HARD_CAP_LIFE_LOOKBACK_DAYS",
    "HARD_CAP_LIFE_MAX_CHARS",
    "HARD_CAP_MEMORY_CONTEXT_CHARS",
    "HARD_CAP_MEMORY_CONTEXT_ITEMS",
    "HARD_CAP_MEMORY_CORE_CHARS",
    "HARD_CAP_MEMORY_CORE_ITEMS",
    "HARD_CAP_OPEN_ITEMS",
    "HARD_CAP_OPEN_ITEMS_CHARS",
    "HARD_CAP_PRIVATE_REPLY_AFTER_CHARS",
    "HARD_CAP_PRIVATE_REPLY_AFTER_TURNS",
    "HARD_CAP_PRIVATE_REPLY_BEFORE_CHARS",
    "HARD_CAP_PRIVATE_REPLY_BEFORE_TURNS",
    "HARD_CAP_PROACTIVE_HISTORY_CHARS",
    "HARD_CAP_PROACTIVE_HISTORY_ROUNDS",
    "HARD_CAP_PROACTIVE_PLAN_ITEMS",
    "HARD_CAP_PROACTIVE_WRITE_ITEMS",
    "HARD_CAP_RELATIONSHIP_CHARS",
    "HARD_CAP_RELATIONSHIP_ITEMS",
    "HARD_CAP_SELF_REVIEW_CHARS",
    "HARD_CAP_SELF_REVIEW_ITEMS",
    "HARD_CAP_SENT_HISTORY_CHARS",
    "HARD_CAP_SENT_HISTORY_LOOKBACK_HOURS",
    "HARD_CAP_SENT_HISTORY_ROUNDS",
    "HARD_CAP_STATE_DIALOGUE_CHARS",
    "HARD_CAP_STATE_DIALOGUE_ITEMS",
    "HARD_CAP_STATE_DIALOGUE_LOOKBACK_DAYS",
    "MODULE_ORDER",
    "clamp_budget",
    "resolve_budget_value",
]
