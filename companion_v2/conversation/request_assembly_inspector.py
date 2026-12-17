"""End-to-End Dry-Run Request Assembly Inspector (PC #730).

Provides a strictly read-only, zero-LLM-call, zero-SQLite-write inspection of how
every prompt segment is assembled across all 5 core scenarios:

1. ``private`` — 私聊核心回复
2. ``group`` — 群聊核心回复
3. ``proactive_single`` — 主动联系（单发）
4. ``proactive_staged`` — 主动联系（多阶段规划 + 撰写）
5. ``state_maintenance`` — 后台角色状态维护

Every returned segment reports:
* ``slot``: ``"system"`` | ``"context_block"`` | ``"round_guidance"``
* ``source_module``: dotted Python module that owns the segment
* ``editable_key``: configuration / prompt override key (empty if system-fixed)
* ``trigger_reason``: concise explanation of why this segment is included
* ``chars`` / ``est_tokens`` / ``pct``: exact size & share of total request tokens
* ``preview``: bounded secret-free preview text
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
from time import perf_counter
from typing import Any

from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import ScopeKind
from companion_v2.model_gateway.cache_diagnostics import estimated_text_tokens
from companion_v2.system_prompts.context import SystemPromptContext

SCENARIOS: tuple[str, ...] = (
    "private",
    "group",
    "proactive_single",
    "proactive_staged",
    "state_maintenance",
)

SCENARIO_LABELS: dict[str, str] = {
    "private": "私聊核心回复",
    "group": "群聊核心回复",
    "proactive_single": "主动联系（单发）",
    "proactive_staged": "主动联系（多阶段）",
    "state_maintenance": "后台角色状态维护",
}

VALID_SLOTS: frozenset[str] = frozenset({"system", "context_block", "round_guidance"})
_PREVIEW_MAX_CHARS = 180


def _preview(text: str) -> str:
    compact = " ".join(str(text or "").split())
    if len(compact) <= _PREVIEW_MAX_CHARS:
        return compact
    return compact[: _PREVIEW_MAX_CHARS - 1] + "…"


def _make_segment(
    *,
    name: str,
    slot: str,
    source_module: str,
    editable_key: str,
    trigger_reason: str,
    text: str,
    config_path: str = "",
    config_view: str = "",
    override_state: str = "default",
) -> dict[str, Any]:
    if slot not in VALID_SLOTS:
        raise ValueError(f"unsupported slot: {slot}")
    body = str(text or "")
    chars = len(body)
    est_tokens = estimated_text_tokens(body) if chars else 0
    resolved_path = config_path or editable_key
    return {
        "name": name,
        "slot": slot,
        "source_module": source_module,
        "editable_key": editable_key,
        "config_path": resolved_path,
        "config_view": config_view,
        "override_state": override_state,
        "trigger_reason": trigger_reason,
        "chars": chars,
        "est_tokens": est_tokens,
        "pct": 0.0,
        "preview": _preview(body),
    }


def _prompt_override_state(overrides: Mapping[str, str], key: str) -> str:
    if key not in overrides:
        return "default"
    return "disabled" if overrides[key] == "" else "override"


def _safe_read_prompt_overrides(application: Any, context: Any) -> dict[str, str]:
    runtime = getattr(application, "runtime", None)
    if context is None or getattr(runtime, "configuration_store", None) is None:
        return {}
    return SystemPromptContext(runtime).overrides(context)


def _safe_read_perception_settings(application: Any, context: Any, at: datetime) -> dict[str, Any]:
    from companion_v2.conversation.perception_settings import read_perception_values
    return read_perception_values(application, context, at)


def _safe_read_first_person_thinking_enabled(application: Any, context: Any, at: datetime) -> bool:
    if application is None or context is None:
        return True
    try:
        from companion_v2.conversation import reply_settings as reply_settings_mod
        defaults = getattr(reply_settings_mod, "THINKING_MONOLOGUE_DEFAULTS", None)
        if not isinstance(defaults, Mapping):
            return False
        default_val = bool(defaults["first_person_thinking_monologue_enabled"])
        reply_group = reply_settings_mod.GROUP
        reply_owner = reply_settings_mod.OWNER
        reply_settings = getattr(application, "reply_settings", None)
        if reply_settings is not None:
            snap = reply_settings.snapshot(getattr(context, "actor", None), context, at)
            return bool(snap.values.get(reply_group + ".first_person_thinking_monologue_enabled", default_val))
        runtime = getattr(application, "runtime", None)
        if runtime is not None and getattr(runtime, "configuration_store", None) is not None:
            from companion_v2.configuration.models import ConfigLayer
            from companion_v2.configuration.registry import FieldDefinition, ValueKind
            field = FieldDefinition(
                reply_group + ".first_person_thinking_monologue_enabled",
                reply_group,
                reply_group,
                ValueKind.BOOLEAN,
                default_val,
                layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW),
                owner_id=reply_owner,
            )
            snap = reply_settings_mod.ReplyConfigurationOwner(runtime).read(
                reply_settings_mod.target_for(context), (field,),
            )
            return bool(snap.fields[field.field_id].value)
        return default_val
    except Exception:
        return False


def _safe_read_minimal_persona_mode(application: Any, context: Any, at: datetime) -> bool:
    if application is None or context is None:
        return True
    try:
        from companion_v2.conversation import reply_settings as reply_settings_mod
        defaults = getattr(reply_settings_mod, "PROMPT_DIET_DEFAULTS", None)
        if not isinstance(defaults, Mapping):
            return False
        default_val = bool(defaults["prompt_minimal_persona_mode"])
        reply_group = reply_settings_mod.GROUP
        reply_owner = reply_settings_mod.OWNER
        reply_settings = getattr(application, "reply_settings", None)
        if reply_settings is not None:
            snap = reply_settings.snapshot(getattr(context, "actor", None), context, at)
            return bool(snap.values.get(reply_group + ".prompt_minimal_persona_mode", default_val))
        runtime = getattr(application, "runtime", None)
        if runtime is not None and getattr(runtime, "configuration_store", None) is not None:
            from companion_v2.configuration.models import ConfigLayer
            from companion_v2.configuration.registry import FieldDefinition, ValueKind
            field = FieldDefinition(
                reply_group + ".prompt_minimal_persona_mode",
                reply_group,
                reply_group,
                ValueKind.BOOLEAN,
                default_val,
                layers=(ConfigLayer.ROLE, ConfigLayer.WINDOW),
                owner_id=reply_owner,
            )
            snap = reply_settings_mod.ReplyConfigurationOwner(runtime).read(
                reply_settings_mod.target_for(context), (field,),
            )
            return bool(snap.fields[field.field_id].value)
        return default_val
    except Exception:
        return True


def _safe_role_persona_text(application: Any, context: Any) -> str:
    try:
        role_state = getattr(application, "role_state", None)
        if role_state is not None and context is not None:
            record = role_state.records.get(context, "current")
            if isinstance(record, Mapping):
                summary = record.get("summary")
                if isinstance(summary, str) and summary.strip():
                    return summary.strip()
    except Exception:
        pass
    return "（当前绑定角色人格底稿，来自 AstrBot Persona）"


def _inspect_core_reply_scenario(
    application: Any,
    context: Any,
    *,
    scenario: str,
    now: datetime,
    overrides: Mapping[str, str],
    perception: Mapping[str, Any],
) -> list[dict[str, Any]]:
    from astrbot_host import core_reply_perception as _perception_mod
    CORE_REPLY_POLICY = _perception_mod.CORE_REPLY_POLICY
    CORE_REPLY_STYLE = _perception_mod.CORE_REPLY_STYLE
    FIRST_PERSON_THINKING_MONOLOGUE = getattr(_perception_mod, "FIRST_PERSON_THINKING_MONOLOGUE", "")
    SLIM_PRIVATE_REPLY_INSTRUCTION = _perception_mod.SLIM_PRIVATE_REPLY_INSTRUCTION
    build_static_contract = _perception_mod.build_static_contract

    is_group = scenario == "group"
    scope_kind = ScopeKind.GROUP if is_group else ScopeKind.PRIVATE
    segments: list[dict[str, Any]] = []

    persona = _safe_role_persona_text(application, context)
    segments.append(_make_segment(
        name="角色人格底稿",
        slot="system",
        source_module="astrbot.core.persona",
        editable_key="persona.system_prompt",
        config_path="persona.system_prompt",
        config_view="persona",
        trigger_reason="所有对话回复的基础角色设定前缀（Zone A 静态）",
        text=persona,
    ))

    policy_body = overrides.get("reply_policy", CORE_REPLY_POLICY)
    style_body = overrides.get("reply_style", CORE_REPLY_STYLE)
    thinking_enabled = _safe_read_first_person_thinking_enabled(application, context, now)
    minimal_persona_mode = _safe_read_minimal_persona_mode(application, context, now)
    thinking_monologue = (
        overrides.get("first_person_thinking_monologue", FIRST_PERSON_THINKING_MONOLOGUE)
        if thinking_enabled and FIRST_PERSON_THINKING_MONOLOGUE
        else ""
    )
    features = {
        "current_time": perception.get("current_time_enabled", True),
        "custom_time_style": "reply_time_style" in overrides,
        "custom_life_reference_style": "reply_life" in overrides,
        "first_person_thinking_monologue": thinking_enabled,
        "minimal_persona_mode": minimal_persona_mode,
    }
    static_contract, _hoisted, _ch = build_static_contract(scope_kind, features, material_rules=overrides)
    perception_sys = "\n".join(filter(None, (
        style_body,
        thinking_monologue,
        policy_body,
        "" if is_group else SLIM_PRIVATE_REPLY_INSTRUCTION,
        static_contract,
    )))
    segments.append(_make_segment(
        name="陪伴感知与自然表达静态契约",
        slot="system",
        source_module="astrbot_host.core_reply_perception",
        editable_key="system.prompts.reply_policy",
        config_path="system.prompts.reply_policy",
        config_view="system_prompts",
        override_state=_prompt_override_state(overrides, "reply_policy"),
        trigger_reason="私聊/群聊固定静态表达与工具规则（Zone A 静态前缀锁定）",
        text=perception_sys,
    ))

    # Zone B daily-pinned stable context blocks.
    if not is_group:
        segments.append(_make_segment(
            name="关系画像 / 人物静态档案 / 角色成长与自检（日级固定）",
            slot="system",
            source_module="astrbot_host.core_reply_context",
            editable_key="perception.daily_pinned_sections",
            config_path="conversation.perception.relationship_context_limit",
            config_view="perception",
            override_state=_prompt_override_state(overrides, "relationship"),
            trigger_reason="私聊窗口开启日级固定缓存（Zone B），日内字节恒定保持 KV-Cache 命中",
            text=overrides.get("relationship") or "【关系画像与人物静态卡】按自然日锁定在系统前缀，日内新增改走尾部增量。",
        ))

    # Context blocks (Zone C).
    bg_items: list[tuple[str, str, str, str, str, str]] = []
    if not is_group:
        bg_items.extend([
            ("当前私聊记忆", "astrbot_host.core_reply_context", "perception.memory",
             "memory.context_items", "memory",
             "命中私聊记忆检索且未完全托管给外部记忆插件时注入"),
            ("角色生活与近期阅读", "astrbot_host.core_reply_context", "perception.life",
             "conversation.perception.life_activity_limit", "perception",
             "私聊窗口启用角色生活感知时注入（未变轮次走 Zone C 状态指纹差分）"),
            ("角色当前状态", "astrbot_host.core_reply_context", "perception.role_state",
             "role.state.reply_state_injection_mode", "state",
             "启用角色身心状态注入（未变轮次走 Zone C 状态指纹差分）"),
            ("私聊时序上下文（private_reply_context）", "astrbot_host.core_reply_perception", "perception.private_reply_context",
             "conversation.perception.private_reply_before_turns", "perception",
             "保留时间戳并经逆向后缀 LCS 与主历史去重对齐"),
        ])
    else:
        bg_items.extend([
            ("群聊参与参考与发言者身份", "astrbot_host.core_reply_context", "group.participation",
             "conversation.presentation.group_wakeup_enabled", "reply",
             "群聊回复启用参与准入参考与发言者识别"),
            ("群成员关系与群公共记忆", "astrbot_host.core_reply_context", "group.memory",
             "memory.group_episode_memory_enabled", "memory",
             "群聊窗口启用群网络和公共记忆检索时注入"),
            ("角色当前状态", "astrbot_host.core_reply_context", "perception.role_state",
             "role.state.reply_state_injection_mode", "state",
             "群聊窗口开启角色状态注入时附带"),
        ])

    for title, mod, key, cfg_path, cfg_view, reason in bg_items:
        sample = json.dumps({
            "section": title,
            "scenario": scenario,
            "budget_hint": {k: perception.get(k) for k in sorted(perception) if k.startswith(("private_reply_", "life_", "memory_"))},
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        segments.append(_make_segment(
            name=title,
            slot="context_block",
            source_module=mod,
            editable_key=key,
            config_path=cfg_path,
            config_view=cfg_view,
            trigger_reason=reason,
            text=sample,
        ))

    # Round guidance (ephemeral user-side turn notes).
    round_text = (
        "【本轮群聊节奏与工具提示】根据本轮准入状态、主动插话开关及媒体能力生成临时提醒（_no_save=True）。"
        if is_group
        else "【本轮动态引导】含本轮当前时间、互动间隔、语音/生图本轮开关与防单调节奏提示（_no_save=True，不落盘不破坏前缀）。"
    )
    segments.append(_make_segment(
        name="本轮临时引导（Turn Notes & 环境时间）",
        slot="round_guidance",
        source_module="astrbot_host.core_reply_tools",
        editable_key="reply_settings.turn_guidance",
        config_path="conversation.perception.current_time_enabled",
        config_view="perception",
        trigger_reason="每轮随时间、模态与节奏动态变化，严格位于用户消息尾部以保护 KV-Cache",
        text=round_text,
    ))
    return segments


def _inspect_proactive_scenario(
    application: Any,
    context: Any,
    *,
    staged: bool,
    now: datetime,
    overrides: Mapping[str, str],
) -> list[dict[str, Any]]:
    from companion_v2.system_prompts.background_rules import (
        CONTACT_EVIDENCE,
        CONTACT_FORMAT,
        CONTACT_GUIDANCE,
        CONTACT_PLAN_FORMAT,
        CONTACT_PLAN_GUIDANCE,
        CONTACT_WRITE_FORMAT,
        CONTACT_WRITE_GUIDANCE,
    )

    segments: list[dict[str, Any]] = []
    cache_sharing_on = True
    try:
        proactive = getattr(application, "proactive", None)
        if proactive is not None and context is not None:
            pref_res = proactive.preferences.read(context, observed_at=now)
            if pref_res.is_success:
                cache_sharing_on = bool(pref_res.unwrap().values.get("cache_sharing_proactive", True))
    except Exception:
        pass

    persona = _safe_role_persona_text(application, context)
    segments.append(_make_segment(
        name="主动联系共享人格前缀" if cache_sharing_on else "主动联系独立角色提示",
        slot="system",
        source_module="companion_v2.proactive.cache_sharing" if cache_sharing_on else "companion_v2.proactive.service",
        editable_key="proactive.cache_sharing_proactive",
        config_path="proactive.contact.cache_sharing_proactive",
        config_view="contact",
        override_state="default" if cache_sharing_on else "override",
        trigger_reason=(
            "默认启用前景缓存共享（cache_sharing_proactive=true），直接复用私聊纯人格前缀命中 KV-Cache"
            if cache_sharing_on
            else "已手动关闭前景缓存共享，使用主动任务独立系统提示"
        ),
        text=persona,
    ))

    if staged:
        segments.append(_make_segment(
            name="阶段 1：主动时机与主题规划指令（proactive.plan）",
            slot="context_block",
            source_module="companion_v2.proactive.staged_prompts",
            editable_key="system.prompts.contact_plan",
            config_path="system.prompts.contact_plan",
            config_view="system_prompts",
            override_state=_prompt_override_state(overrides, "contact_plan"),
            trigger_reason="多阶段主动联系先筛选机会、决定意图与切入角度",
            text="\n".join(filter(None, (
                overrides.get("contact_plan", CONTACT_PLAN_GUIDANCE).strip(),
                CONTACT_EVIDENCE, CONTACT_PLAN_FORMAT.strip(),
            ))),
        ))

    segments.append(_make_segment(
        name="主动背景材料包（日程/生活/近期对话/事件信号）",
        slot="context_block",
        source_module="companion_v2.proactive.service",
        editable_key="proactive.context_materials",
        config_path="proactive.contact.generation_history_limit",
        config_view="contact",
        trigger_reason="封装近期私聊摘要、主动历史、事件触发源与冷却状态，作为结构化材料供模型决策",
        text=json.dumps({
            "scenario": "proactive_staged" if staged else "proactive_single",
            "cache_sharing": cache_sharing_on,
            "observed_at": stamp(now),
            "materials": ["recent_dialogue", "sent_history", "role_state", "life", "opportunity"],
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    ))

    prompt_key, guidance, protocol = (
        ("contact_write", CONTACT_WRITE_GUIDANCE, CONTACT_WRITE_FORMAT) if staged
        else ("contact_compose", CONTACT_GUIDANCE, CONTACT_FORMAT)
    )
    segments.append(_make_segment(
        name="主动撰写与输出契约引导（proactive.contact）",
        slot="round_guidance",
        source_module="companion_v2.proactive.staged_prompts" if staged else "companion_v2.proactive.prompts",
        editable_key=f"system.prompts.{prompt_key}",
        config_path=f"system.prompts.{prompt_key}",
        config_view="system_prompts",
        override_state=_prompt_override_state(overrides, prompt_key),
        trigger_reason="约束 JSON 决策格式（send/skip）、口语自然度、分段与防重复规则",
        text="\n".join(filter(None, (overrides.get(prompt_key, guidance).strip(), CONTACT_EVIDENCE, protocol.strip()))),
    ))
    return segments


def _inspect_state_maintenance_scenario(
    application: Any,
    context: Any,
    *,
    now: datetime,
    overrides: Mapping[str, str],
) -> list[dict[str, Any]]:
    from companion_v2.system_prompts.background_rules import STATE_EVIDENCE, STATE_MAINTENANCE_FORMAT, STATE_MAINTENANCE_GUIDANCE

    segments: list[dict[str, Any]] = []
    segments.append(_make_segment(
        name="角色设定与状态维护系统前缀",
        slot="system",
        source_module="companion_v2.role_work.state.maintenance",
        editable_key="role_state.persona_base",
        config_path="persona.system_prompt",
        config_view="persona",
        trigger_reason="保持角色人格与作息基线一致，不随单次对话变动",
        text=_safe_role_persona_text(application, context),
    ))
    segments.append(_make_segment(
        name="状态上下文材料（上一版状态/日程/作息/近期有效对话）",
        slot="context_block",
        source_module="companion_v2.role_work.state.maintenance",
        editable_key="role_state.maintenance_dialogue_limit",
        config_path="role.state.maintenance_dialogue_limit",
        config_view="state",
        trigger_reason="仅在存在有效新对话、日程跨越或环境信号变化时触发（纯空闲时段翻转走确定性回落跳过 LLM）",
        text=json.dumps({
            "scenario": "state_maintenance",
            "observed_at": stamp(now),
            "inputs": ["previous_state", "calendar_schedule", "body_clock", "recent_non_phatic_dialogue"],
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    ))
    segments.append(_make_segment(
        name="状态维护推理指导与 JSON Schema 约束",
        slot="round_guidance",
        source_module="companion_v2.role_work.state.maintenance",
        editable_key="system.prompts.state_maintenance",
        config_path="system.prompts.state_maintenance",
        config_view="system_prompts",
        override_state=_prompt_override_state(overrides, "state_maintenance"),
        trigger_reason="约束状态维度更新边界、真实性原则与输出格式",
        text="\n".join(filter(None, (
            overrides.get("state_maintenance", STATE_MAINTENANCE_GUIDANCE).strip(),
            STATE_EVIDENCE, STATE_MAINTENANCE_FORMAT.strip(),
        ))),
    ))
    return segments


def inspect_request_assembly(
    application: Any,
    context: Any,
    *,
    scenario: str = "private",
    now: datetime | None = None,
) -> dict[str, Any]:
    """Perform a strictly read-only dry-run assembly breakdown for one of the 5 scenarios.

    Guarantees:
    * 0 LLM calls
    * 0 SQLite writes
    * Deterministic ordered segments with ``slot``, ``source_module``, ``editable_key``,
      ``trigger_reason``, ``chars``, ``est_tokens``, and ``pct``
    """
    started = perf_counter()
    normalized = str(scenario or "private").strip().lower()
    if normalized not in SCENARIOS:
        raise ValueError(f"unsupported scenario '{scenario}'; expected one of {SCENARIOS}")

    current_now = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    if current_now.tzinfo is None:
        current_now = current_now.replace(tzinfo=timezone.utc)

    overrides = _safe_read_prompt_overrides(application, context)
    perception = _safe_read_perception_settings(application, context, current_now)

    if normalized in ("private", "group"):
        segments = _inspect_core_reply_scenario(
            application, context, scenario=normalized, now=current_now,
            overrides=overrides, perception=perception,
        )
    elif normalized == "proactive_single":
        segments = _inspect_proactive_scenario(
            application, context, staged=False, now=current_now, overrides=overrides,
        )
    elif normalized == "proactive_staged":
        segments = _inspect_proactive_scenario(
            application, context, staged=True, now=current_now, overrides=overrides,
        )
    else:
        segments = _inspect_state_maintenance_scenario(
            application, context, now=current_now, overrides=overrides,
        )

    total_chars = sum(seg["chars"] for seg in segments)
    total_tokens = sum(seg["est_tokens"] for seg in segments)
    slot_totals: dict[str, dict[str, Any]] = {
        slot: {"chars": 0, "est_tokens": 0, "pct": 0.0, "segment_count": 0}
        for slot in ("system", "context_block", "round_guidance")
    }
    for seg in segments:
        seg["pct"] = round((seg["est_tokens"] / total_tokens) * 100.0, 2) if total_tokens > 0 else 0.0
        bucket = slot_totals[seg["slot"]]
        bucket["chars"] += seg["chars"]
        bucket["est_tokens"] += seg["est_tokens"]
        bucket["segment_count"] += 1
    for bucket in slot_totals.values():
        bucket["pct"] = round((bucket["est_tokens"] / total_tokens) * 100.0, 2) if total_tokens > 0 else 0.0

    elapsed_ms = round((perf_counter() - started) * 1000.0, 2)
    return {
        "scenario": normalized,
        "scenario_label": SCENARIO_LABELS[normalized],
        "available_scenarios": [{"id": s, "label": SCENARIO_LABELS[s]} for s in SCENARIOS],
        "dry_run": True,
        "llm_calls": 0,
        "sqlite_writes": 0,
        "elapsed_ms": elapsed_ms,
        "inspected_at": stamp(current_now),
        "total_chars": total_chars,
        "total_est_tokens": total_tokens,
        "slot_totals": slot_totals,
        "segments": segments,
    }
