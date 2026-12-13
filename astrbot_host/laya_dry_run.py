"""Zero-side-effect dry-run sandbox for Laya Control Center ("试测一句话").

Evaluates enabled decision modules in parallel against a read-only
``LayaDecisionService(record_ledger=False, runtime=None)`` without writing to
SQLite, mutating cooldowns, or modifying any conversation/role state.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from datetime import datetime, timezone
import json
import math
import numbers
from time import perf_counter
from typing import Any

from companion_v2.conversation import private_closing
try:
    from companion_v2.conversation.group_view_rhythm import (
        DEFAULT_WAIT_WATCH_SECONDS,
        MAX_CONSECUTIVE_WAITS,
        deterministic_view_draw,
        regular_turn_budget,
        resolve_talk_value,
        view_probability,
    )
except ImportError:
    from companion_v2.execution.models import digest as _rhythm_digest

    _GROUP_TALK_VALUE_PRESETS = {
        "off": 0.0,
        "quiet": 0.15,
        "normal": 0.35,
        "active": 0.60,
    }
    DEFAULT_WAIT_WATCH_SECONDS = 12.0
    MAX_CONSECUTIVE_WAITS = 3

    def resolve_talk_value(raw: Any, *, default: float = 0.0) -> float:
        def _clamp(value: float) -> float:
            return max(0.0, min(1.0, value))

        if raw is None or isinstance(raw, bool):
            return _clamp(float(default))
        if isinstance(raw, str):
            key = raw.strip().lower()
            if not key:
                return _clamp(float(default))
            if key in _GROUP_TALK_VALUE_PRESETS:
                return _GROUP_TALK_VALUE_PRESETS[key]
            try:
                parsed = float(key)
            except ValueError:
                return _clamp(float(default))
            return _clamp(parsed) if math.isfinite(parsed) else _clamp(float(default))
        if isinstance(raw, (int, float)):
            parsed = float(raw)
            return _clamp(parsed) if math.isfinite(parsed) else _clamp(float(default))
        return _clamp(float(default))

    def view_probability(talk_value: Any) -> float:
        v = resolve_talk_value(talk_value)
        return round(v * v, 6)

    def regular_turn_budget(talk_value: Any) -> int:
        v = resolve_talk_value(talk_value)
        if v <= 0.0:
            return 0
        cap = 8 if v < 0.5 else 16
        return min(cap, max(1, math.ceil(16.0 * v)))

    def deterministic_view_draw(
        scope_key: str,
        event_id: str,
        probability: float,
        *,
        salt: str = "natural_view",
    ) -> bool:
        if probability <= 0.0:
            return False
        if probability >= 1.0:
            return True
        token = _rhythm_digest(["group-view-rhythm.v1", salt, str(scope_key), str(event_id)])
        sample = int(token[:16], 16) / float(1 << 64)
        return sample < probability
from companion_v2.conversation.multimodal_gate import evaluate_sticker_gate
from companion_v2.conversation.private_closing import closing_categories
from companion_v2.decision import LayaDecisionService, LayaSettingsStore
from companion_v2.decision.prompt import (
    group_repeat_worthy_question,
    harassment_triage_question,
    private_closing_question,
    qq_pre_reply_reaction_question,
    render_group_repeat_worthy_state,
    render_harassment_triage_state,
    render_private_closing_state,
    render_qq_pre_reply_reaction_state,
)
from companion_v2.decision.schemas import TEMPORAL_RECALL_SCOPE_CHOICES
from companion_v2.decision.turn_intent_bundle import (
    TurnIntentBundle,
    compose_turn_intent_questions,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)
try:
    from companion_v2.expression.post_reply_sticker import (
        DEFAULT_POST_REPLY_STICKER_MIN_SCORE,
        DEFAULT_POST_REPLY_STICKER_PROBABILITY,
        SUPPRESSED_TURN_POSTURES,
    )
except ImportError:
    DEFAULT_POST_REPLY_STICKER_MIN_SCORE = 0.74
    DEFAULT_POST_REPLY_STICKER_PROBABILITY = 0.38
    SUPPRESSED_TURN_POSTURES = frozenset({"serious", "distressed", "hostile"})

from .laya_client import LayaDecisionClient
from .laya_manifest import memory_companion_laya_status
from .private_reply_decision import (
    HEAD as _PRIVATE_REPLY_HEAD,
    QUESTIONS as _PRIVATE_REPLY_QUESTIONS,
    _acknowledgement as _is_brief_acknowledgement,
)
from .private_semantic_debounce import fast_path_complete_reason


_DRY_RUN_TIMEOUT_SECONDS = 2.5

_DEBOUNCE_SUMMARIES = {
    "complete": "判断为已说完，可直接回复",
    "unfinished": "判断为话还没说完，继续等待补句",
    "uncertain": "语意略显截断，保守处理",
}
_PRIVATE_REPLY_SUMMARIES = {
    "reply": "需要回应当前消息，正常进入回复",
    "wait": "对方可能还在组织后半句，短暂等待补充",
    "silent": "简短附和或收束回应，可礼貌保持安静",
}
_HARASSMENT_SUMMARIES = {
    "safe": "正常交流，放行",
    "playful": "友好玩笑，不拦截",
    "boundary_push": "疑似越界试探，触发边界留意",
    "harassment": "明确骚扰或攻击，触发拦截阶梯",
}
_POSTURE_SUMMARIES = {
    "casual_banter": "轻松日常闲聊，自然接话",
    "emotional_comfort": "情绪倾诉，优先温和陪伴",
    "practical_task": "具体问答或任务，清晰作答",
    "brief_ack": "简短附和确认，轻快回应",
}
_MULTIMODAL_SUMMARIES = {
    "appropriate": "语境自然，允许附带表情包/多媒体",
    "inappropriate": "当前语境偏严肃或技术向，抑制表情包",
}
_CLOSING_SUMMARIES = {
    "continue_chat": "话题仍在继续，正常回复",
    "natural_close": "自然收尾道别，可安静结束",
    "soft_ack_close": "礼貌轻声附和，若已道别可不打扰",
}
_GROUP_ACTION_SUMMARIES = {
    "reply": "判定与机器人相关，正常回应",
    "interject": "判定存在自然插话机会，轻量加入",
    "clarify": "判定需要确认对象后回应",
    "wait": "对方尚未说完，先等待",
    "silent": "群友间正常闲聊或无需回复，保持旁听",
}
_REPEAT_SUMMARIES = {
    "join_meme": "轻松玩梗队形，可跟风复读",
    "interrupt_playful": "轻松队形，可俏皮打断",
    "skip_serious": "严肃或敏感话题，不参与复读",
}
_QQ_EMOJI_LABELS = {
    "thinking": "贴 🤔 思考中",
    "ok": "贴 👌 收到",
    "thumbs_up": "贴 👍 赞同",
    "celebrate": "贴 🎉 庆祝",
    "surprised": "贴 😲 惊讶",
    "smile": "贴 😊 可爱微笑",
    "skip": "严肃或不适语境，跳过贴表情",
}
_TEMPORAL_RECALL_SUMMARIES = {
    "none": "未提及特定历史时间窗，走常规混合记忆检索",
    "recent_moments": "指向刚才/几分钟内，优先缩窄到极近期片段",
    "today_morning": "指向今天早上/上午时段记忆",
    "today_noon": "指向今天中午/午休时段记忆",
    "today_afternoon": "指向今天下午时段记忆",
    "today_evening": "指向今天晚上/傍晚时段记忆",
    "today_all": "指向今天全天范围记忆",
    "yesterday": "指向昨天/昨晚范围记忆",
    "recent_days": "指向这几天/近一周范围记忆",
    "specific_past": "指向更早历史时段或明确往事",
}


def _safe_confidence(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return None
    num = float(value)
    if not math.isfinite(num):
        return None
    if -1e-9 <= num <= 1.0 + 1e-9:
        return round(min(1.0, max(0.0, num)), 4)
    return None


def _extract_answer_confidence(answer: Any) -> float | None:
    if not isinstance(answer, Mapping):
        return None
    conf = _safe_confidence(answer.get("answer_confidence"))
    if conf is not None:
        return conf
    conf = _safe_confidence(answer.get("confidence"))
    if conf is not None:
        return conf
    probs = answer.get("probabilities")
    choice = answer.get("choice")
    if isinstance(probs, Mapping) and isinstance(choice, str):
        return _safe_confidence(probs.get(choice))
    return None


def _card(
    *,
    module: str,
    label: str,
    verdict: str,
    tone: str,
    summary: str,
    confidence: float | None = None,
    latency_ms: int = 0,
    engine: str = "rules",
    fallback_reason: str = "",
    skipped_reason: str = "",
) -> dict[str, Any]:
    return {
        "module": module,
        "label": label,
        "verdict": str(verdict),
        "tone": tone,
        "summary": summary,
        "confidence": confidence,
        "latency_ms": max(0, int(latency_ms)),
        "engine": engine,
        "fallback_reason": str(fallback_reason or ""),
        "skipped_reason": str(skipped_reason or ""),
    }


def _backend_ready(service: LayaDecisionService, values: Mapping[str, Any]) -> tuple[bool, str]:
    if values.get("enabled") is not True:
        return False, "laya_disabled"
    breaker = service.breaker_state()
    if breaker.get("state") == "open":
        return False, "laya_circuit_open"
    mode = str(values.get("mode") or "")
    if mode not in {"local", "astrbot", "gemini_decision"} and not str(values.get("endpoint") or "").strip():
        return False, "laya_endpoint_missing"
    return True, ""


async def _evaluate_turn_intent_bundle(
    service: LayaDecisionService,
    values: Mapping[str, Any],
    *,
    text: str,
    scope_kind: str,
    ready: bool,
    not_ready_reason: str,
) -> tuple[dict[str, Any], TurnIntentBundle | None]:
    label = "单次意图汇总"
    started = perf_counter()
    if not values.get("turn_intent_bundle_enabled", True):
        return _card(
            module="turn_intent_bundle",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="单次意图汇总加速当前未开启",
            latency_ms=0,
            engine="skipped",
            skipped_reason="turn_intent_bundle_disabled",
        ), None
    if not ready:
        return _card(
            module="turn_intent_bundle",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="Laya 尚未就绪，回退各模块本地规则",
            latency_ms=0,
            engine="skipped",
            skipped_reason=not_ready_reason,
        ), None
    facts = {"scope_kind": scope_kind, "message_kind": "text", "user_text": text}
    questions = compose_turn_intent_questions(
        scope_kind=scope_kind,
        active_capabilities=("voice", "reactions", "image", "qq_reaction"),
        prior_closing_active=(scope_kind == "private"),
        has_recent_sticker=True,
    )
    state = render_turn_intent_state(facts, questions)
    try:
        res = await service.classify_questions(
            state,
            questions,
            logical_source="dry_run_bundle",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
            allow_partial=True,
        )
    except Exception as error:
        return _card(
            module="turn_intent_bundle",
            label=label,
            verdict="fallback",
            tone="warn",
            summary="单次意图汇总调用失败，自动降级",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        ), None
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="turn_intent_bundle",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="Laya 跳过本轮汇总",
            latency_ms=elapsed,
            engine="skipped",
            skipped_reason=str(res.get("reason") or "laya_skipped"),
        ), None
    answers = res.get("answers") or {}
    bundle = parse_turn_intent_bundle(answers, asked_questions=questions, scope_kind=scope_kind)
    confs = [c for a in answers.values() if (c := _extract_answer_confidence(a)) is not None]
    avg_conf = round(sum(confs) / len(confs), 4) if confs else None
    verdict = f"{bundle.turn_posture} · {bundle.turn_tone} · recall:{bundle.memory_recall_need}"
    tone = "warn" if bundle.turn_posture in {"distressed", "hostile"} else "allow"
    summary = (
        f"单次合并 {len(bundle.evaluated_heads)} 项判断：姿态={bundle.turn_posture}，"
        f"语气={bundle.turn_tone}，媒体={bundle.media_request}，记忆={bundle.memory_recall_need}"
    )
    return _card(
        module="turn_intent_bundle",
        label=label,
        verdict=verdict,
        tone=tone,
        summary=summary,
        confidence=avg_conf,
        latency_ms=elapsed,
        engine="laya",
    ), bundle


async def _run_turn_intent_bundle(
    service: LayaDecisionService,
    values: Mapping[str, Any],
    *,
    text: str,
    scope_kind: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    card, _bundle = await _evaluate_turn_intent_bundle(
        service,
        values,
        text=text,
        scope_kind=scope_kind,
        ready=ready,
        not_ready_reason=not_ready_reason,
    )
    return card


async def _run_private_debounce(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "私聊连续输入语义补话"
    started = perf_counter()
    fast_reason = fast_path_complete_reason(text, 10.0)
    if fast_reason is not None:
        return _card(
            module="private_debounce",
            label=label,
            verdict="complete",
            tone="allow",
            summary=f"0ms 快速规则直通（{fast_reason}）：判定已说完",
            latency_ms=0,
            engine="rules",
        )
    if not ready:
        return _card(
            module="private_debounce",
            label=label,
            verdict="complete",
            tone="allow",
            summary="Laya 未就绪，按静默计时规则收口",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_turn_completeness(
            {"scope_kind": "private", "user_text": text},
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="private_debounce",
            label=label,
            verdict="complete",
            tone="allow",
            summary="Laya 补话判断异常，按计时规则收口",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="private_debounce",
            label=label,
            verdict="complete",
            tone="allow",
            summary="Laya 跳过补话判断，按计时规则收口",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    choice = str(res.get("turn_state") or "complete")
    tone = "wait" if choice == "unfinished" else ("neutral" if choice == "uncertain" else "allow")
    return _card(
        module="private_debounce",
        label=label,
        verdict=choice,
        tone=tone,
        summary=_DEBOUNCE_SUMMARIES.get(choice, choice),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_private_reply_decision(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "私聊接话判断"
    started = perf_counter()
    if len(text) > 480 or private_closing.question_or_request(text):
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="明确提问、请求或较长消息，0ms 规则直通回复",
            latency_ms=0,
            engine="rules",
        )
    if not ready:
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="Laya 未就绪，按默认流程直接回复",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    observed_at = datetime.now(timezone.utc).isoformat()
    sample_assistant = "刚才我们聊到这儿，有需要随时叫我。"
    facts = {
        "current_message": text,
        "observed_at": observed_at,
        "last_assistant": {"at": observed_at, "text": sample_assistant},
        "unanswered_user_message": False,
        "dialogue": [
            {"speaker": "assistant", "text": sample_assistant},
            {"speaker": "user", "text": text[:360]},
        ],
    }
    try:
        res = await service.classify_questions(
            json.dumps(facts, ensure_ascii=False),
            _PRIVATE_REPLY_QUESTIONS,
            logical_source="dry_run_private_reply_decision",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="私聊接话判断降级，按默认流程直接回复",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="私聊接话判断跳过，按默认流程直接回复",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    answer = (res.get("answers") or {}).get(_PRIVATE_REPLY_HEAD) or {}
    choice = str(answer.get("choice") or "reply")
    if choice not in _PRIVATE_REPLY_QUESTIONS[_PRIVATE_REPLY_HEAD]["criteria"]:
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="返回选项超出范围，安全回落直接回复",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason="laya_contract_invalid",
        )
    confidence = _extract_answer_confidence(answer)
    if choice == "silent" and not _is_brief_acknowledgement(text):
        return _card(
            module="private_reply_decision",
            label=label,
            verdict="reply",
            tone="allow",
            summary="非简短附和或表情，安全守卫回落正常回复",
            confidence=confidence,
            latency_ms=elapsed,
            engine="laya",
            fallback_reason="dialogue_needs_reply",
        )
    tone = "wait" if choice == "wait" else ("silence" if choice == "silent" else "allow")
    return _card(
        module="private_reply_decision",
        label=label,
        verdict=choice,
        tone=tone,
        summary=_PRIVATE_REPLY_SUMMARIES.get(choice, choice),
        confidence=confidence,
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_harassment_triage(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "防骚扰边界语义分诊"
    started = perf_counter()
    if not ready:
        return _card(
            module="harassment_triage",
            label=label,
            verdict="safe",
            tone="allow",
            summary="Laya 未就绪，仅走 0ms 关键词/频率规则",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_questions(
            render_harassment_triage_state(text),
            harassment_triage_question(),
            logical_source="dry_run_harassment",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="harassment_triage",
            label=label,
            verdict="safe",
            tone="allow",
            summary="语义分诊调用降级，默认放行",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="harassment_triage",
            label=label,
            verdict="safe",
            tone="allow",
            summary="语义分诊跳过，默认放行",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    answer = (res.get("answers") or {}).get("harassment_triage") or {}
    choice = str(answer.get("choice") or "safe")
    tone = "silence" if choice == "harassment" else ("warn" if choice == "boundary_push" else "allow")
    return _card(
        module="harassment_triage",
        label=label,
        verdict=choice,
        tone=tone,
        summary=_HARASSMENT_SUMMARIES.get(choice, choice),
        confidence=_extract_answer_confidence(answer),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_passive_cadence(
    service: LayaDecisionService,
    *,
    text: str,
    scope_kind: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "日常对话防单调节奏"
    started = perf_counter()
    if not ready:
        return _card(
            module="passive_cadence",
            label=label,
            verdict="casual_banter",
            tone="allow",
            summary="Laya 未就绪，走本地防单调规则",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_passive_posture(
            {"scope_kind": scope_kind, "user_text": text},
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="passive_cadence",
            label=label,
            verdict="casual_banter",
            tone="allow",
            summary="姿态分类降级，回退本地规则",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="passive_cadence",
            label=label,
            verdict="casual_banter",
            tone="allow",
            summary="姿态分类跳过，回退本地规则",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    choice = str(res.get("turn_posture") or "casual_banter")
    tone = "wait" if choice == "emotional_comfort" else "allow"
    return _card(
        module="passive_cadence",
        label=label,
        verdict=choice,
        tone=tone,
        summary=_POSTURE_SUMMARIES.get(choice, choice),
        confidence=_safe_confidence(res.get("confidence")),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_multimodal_gate(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "语音 / 表情包 / 配图触发门控"
    started = perf_counter()
    tier1 = await evaluate_sticker_gate(user_text=text, engine="rules_only")
    if not tier1.allow:
        return _card(
            module="multimodal_gate",
            label=label,
            verdict="inappropriate",
            tone="silence",
            summary=f"0ms 规则抑制：{tier1.reason}",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
        )
    if not ready:
        return _card(
            module="multimodal_gate",
            label=label,
            verdict="appropriate",
            tone="allow",
            summary="0ms 规则放行（Laya 未就绪）",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_multimodal_gate(
            {"user_text": text},
            question_key="sticker_appropriate",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="multimodal_gate",
            label=label,
            verdict="appropriate",
            tone="allow",
            summary="多模态门控调用降级，沿用 0ms 规则放行",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="multimodal_gate",
            label=label,
            verdict="appropriate",
            tone="allow",
            summary="多模态门控跳过，沿用 0ms 规则放行",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    choice = str(res.get("sticker_appropriate") or "appropriate")
    return _card(
        module="multimodal_gate",
        label=label,
        verdict=choice,
        tone="allow" if choice == "appropriate" else "silence",
        summary=_MULTIMODAL_SUMMARIES.get(choice, choice),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_qq_reaction(
    service: LayaDecisionService,
    *,
    text: str,
    scope_kind: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "QQ 消息气泡贴回应"
    started = perf_counter()
    if not ready:
        return _card(
            module="qq_pre_reply_reaction",
            label=label,
            verdict="static",
            tone="neutral",
            summary="Laya 未就绪，回落固定表情编号",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_questions(
            render_qq_pre_reply_reaction_state(text, scope_kind=scope_kind),
            qq_pre_reply_reaction_question(),
            logical_source="dry_run_qq_reaction",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="qq_pre_reply_reaction",
            label=label,
            verdict="static",
            tone="neutral",
            summary="动态贴表情判断降级，回落固定表情",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="qq_pre_reply_reaction",
            label=label,
            verdict="static",
            tone="neutral",
            summary="动态贴表情跳过，回落固定表情",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    answer = (res.get("answers") or {}).get("qq_reaction_emoji") or {}
    choice = str(answer.get("choice") or "skip")
    return _card(
        module="qq_pre_reply_reaction",
        label=label,
        verdict=choice,
        tone="silence" if choice == "skip" else "allow",
        summary=_QQ_EMOJI_LABELS.get(choice, choice),
        confidence=_extract_answer_confidence(answer),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_private_closing(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "私聊收尾守卫"
    started = perf_counter()
    cats = closing_categories(text)
    if not ready:
        verdict = "natural_close" if cats else "continue_chat"
        return _card(
            module="private_closing",
            label=label,
            verdict=verdict,
            tone="silence" if cats else "allow",
            summary=(f"本地规则命中收尾词（{','.join(cats)}）" if cats else "本地规则未命中道别词，正常回复"),
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_questions(
            render_private_closing_state(text, last_assistant_closing=True),
            private_closing_question(),
            logical_source="dry_run_private_closing",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        verdict = "natural_close" if cats else "continue_chat"
        return _card(
            module="private_closing",
            label=label,
            verdict=verdict,
            tone="silence" if cats else "allow",
            summary="收尾语义判断降级，回退本地词典规则",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        verdict = "natural_close" if cats else "continue_chat"
        return _card(
            module="private_closing",
            label=label,
            verdict=verdict,
            tone="silence" if cats else "allow",
            summary="收尾语义判断跳过，回退本地规则",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=str(res.get("reason") or "laya_skipped"),
        )
    answer = (res.get("answers") or {}).get("private_closing_intent") or {}
    choice = str(answer.get("choice") or "continue_chat")
    return _card(
        module="private_closing",
        label=label,
        verdict=choice,
        tone="allow" if choice == "continue_chat" else "silence",
        summary=_CLOSING_SUMMARIES.get(choice, choice),
        confidence=_extract_answer_confidence(answer),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_group_wakeup_review(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "群聊提问与兴趣复核"
    started = perf_counter()
    if not ready:
        return _card(
            module="group_wakeup_review",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="Laya 未就绪，仅按群聊规则评分判断",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    facts = {
        "scope_kind": "group",
        "message_kind": "text",
        "user_text": text,
        "candidate_reason": "question",
        "group_participation_policy": {
            "question_enabled": True,
            "interjection_enabled": True,
            "gray_zone_review": True,
        },
    }
    try:
        res = await asyncio.wait_for(
            service.decide(facts, action_only=True, timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS),
            timeout=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        return _card(
            module="group_wakeup_review",
            label=label,
            verdict="fallback",
            tone="neutral",
            summary="群聊复核调用超时降级，沿用规则结果",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason="laya_inference_timeout",
        )
    except Exception as error:
        return _card(
            module="group_wakeup_review",
            label=label,
            verdict="fallback",
            tone="neutral",
            summary="群聊复核调用降级，沿用规则结果",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="group_wakeup_review",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="群聊复核跳过",
            latency_ms=elapsed,
            engine="skipped",
            skipped_reason=str(res.get("reason") or "laya_skipped"),
        )
    action = str((res.get("decision") or {}).get("action") or "silent")
    tone = "wait" if action == "wait" else ("silence" if action == "silent" else "allow")
    return _card(
        module="group_wakeup_review",
        label=label,
        verdict=action,
        tone=tone,
        summary=_GROUP_ACTION_SUMMARIES.get(action, action),
        confidence=_safe_confidence(res.get("action_confidence")),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_group_repeat(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    label = "群聊复读跟风"
    started = perf_counter()
    if not ready:
        return _card(
            module="group_repeat",
            label=label,
            verdict="join_meme",
            tone="neutral",
            summary="Laya 未就绪，沿用群聊复读规则",
            latency_ms=0,
            engine="rules",
            fallback_reason=not_ready_reason,
        )
    try:
        res = await service.classify_questions(
            render_group_repeat_worthy_state(text),
            group_repeat_worthy_question(),
            logical_source="dry_run_group_repeat",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="group_repeat",
            label=label,
            verdict="skip_serious",
            tone="neutral",
            summary="群聊复读判断降级",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="rules",
            fallback_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="group_repeat",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="群聊复读判断跳过",
            latency_ms=elapsed,
            engine="skipped",
            skipped_reason=str(res.get("reason") or "laya_skipped"),
        )
    answer = (res.get("answers") or {}).get("group_repeat_worthy") or {}
    choice = str(answer.get("choice") or "skip_serious")
    return _card(
        module="group_repeat",
        label=label,
        verdict=choice,
        tone="silence" if choice == "skip_serious" else "allow",
        summary=_REPEAT_SUMMARIES.get(choice, choice),
        confidence=_extract_answer_confidence(answer),
        latency_ms=elapsed,
        engine="laya",
    )


def _runtime_section(plugin_config: Mapping[str, Any] | None) -> Mapping[str, Any]:
    if not isinstance(plugin_config, Mapping):
        return {}
    section = plugin_config.get("runtime")
    return section if isinstance(section, Mapping) else {}


def _safe_unit_float(value: Any, default: float) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        return default
    num = float(value)
    if not math.isfinite(num) or not 0.0 <= num <= 1.0:
        return default
    return num


def _build_group_view_rhythm_card(
    *,
    text: str,
    wakeup_card: Mapping[str, Any],
    plugin_config: Mapping[str, Any] | None,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    """Zero-side-effect preview of group natural-view draw and Laya wait-observe timer."""
    label = "群聊自然看群观望节奏"
    runtime_cfg = _runtime_section(plugin_config)
    talk_value = resolve_talk_value(runtime_cfg.get("group_talk_value", 0.0))
    prob = view_probability(talk_value)
    budget = regular_turn_budget(talk_value)
    wait_sec = int(DEFAULT_WAIT_WATCH_SECONDS)

    if wakeup_card.get("engine") == "laya" and wakeup_card.get("verdict") == "wait":
        if talk_value > 0.0:
            summary = (
                f"Laya 判定先观望：触发 {wait_sec}s 观望计时（最多连等 {MAX_CONSECUTIVE_WAITS} 次）；"
                f"当前活跃度 talk_value={talk_value:.2f}（看群概率 {prob * 100:.1f}%，周期预算 {budget} 轮）"
            )
        else:
            summary = (
                f"Laya 判定先观望：触发 {wait_sec}s 观望计时（最多连等 {MAX_CONSECUTIVE_WAITS} 次；"
                "全局 talk_value=0.00，仅在角色/窗口开启活跃度后启用自然抽样）"
            )
        return _card(
            module="group_view_rhythm",
            label=label,
            verdict="wait_observe",
            tone="wait",
            summary=summary,
            confidence=_safe_confidence(wakeup_card.get("confidence")),
            latency_ms=int(wakeup_card.get("latency_ms") or 0),
            engine="laya",
        )

    if talk_value <= 0.0:
        return _card(
            module="group_view_rhythm",
            label=label,
            verdict="disabled",
            tone="neutral",
            summary="全局群聊自然活跃度为 0.00，仅保留显式 @ 与既有唤醒策略（若角色/窗口单独设置了 talk_value 将在实聊生效）",
            latency_ms=0,
            engine="skipped",
            skipped_reason="group_talk_value_disabled",
        )

    admit = deterministic_view_draw("dry_run:group", text, prob, salt="natural_view")
    fallback = not_ready_reason if not ready else ""
    if admit:
        summary = (
            f"talk_value={talk_value:.2f}（P_view={prob * 100:.1f}%，周期预算 {budget} 轮）："
            + (
                "本句命中自然看群抽样，进入 Laya 观望/插话评估"
                if ready
                else "本句命中自然看群抽样，但 Laya 未就绪，仅在开启无 Laya 回退时生效"
            )
        )
        return _card(
            module="group_view_rhythm",
            label=label,
            verdict="natural_view",
            tone="allow",
            summary=summary,
            confidence=round(prob, 4),
            latency_ms=0,
            engine="rules",
            fallback_reason=fallback,
        )

    summary = (
        f"talk_value={talk_value:.2f}（P_view={prob * 100:.1f}%，周期预算 {budget} 轮）："
        "本句未命中自然看群抽样，安静跳过不耗模型"
    )
    return _card(
        module="group_view_rhythm",
        label=label,
        verdict="skip_quiet",
        tone="silence",
        summary=summary,
        confidence=round(1.0 - prob, 4),
        latency_ms=0,
        engine="rules",
        fallback_reason=fallback,
    )


async def _build_post_reply_sticker_card(
    *,
    text: str,
    bundle: TurnIntentBundle | None,
    bundle_card: Mapping[str, Any],
    plugin_config: Mapping[str, Any] | None,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    """Zero-side-effect preview of the post-reply sticker guard (never sends or mutates cooldowns)."""
    label = "回复后极速表情补片护栏"
    runtime_cfg = _runtime_section(plugin_config)
    enabled = runtime_cfg.get("post_reply_sticker_enabled") is True
    min_score = _safe_unit_float(runtime_cfg.get("post_reply_sticker_min_score"), DEFAULT_POST_REPLY_STICKER_MIN_SCORE)
    send_prob = _safe_unit_float(runtime_cfg.get("post_reply_sticker_probability"), DEFAULT_POST_REPLY_STICKER_PROBABILITY)

    has_bundle = bundle is not None and bundle.source != "fallback"
    pref = str(bundle.sticker_pref_signal or "none").strip().lower() if has_bundle else "none"
    posture = str(bundle.turn_posture or "casual").strip().lower() if has_bundle else "casual"
    bundle_latency = int(bundle_card.get("latency_ms") or 0) if has_bundle else 0

    if not enabled:
        extra = ""
        if has_bundle and (pref == "opt_out" or posture in SUPPRESSED_TURN_POSTURES):
            extra = f"；同时本轮意图包护栏也会抑制补发（posture={posture}，pref={pref}）"
        return _card(
            module="post_reply_sticker",
            label=label,
            verdict="disabled",
            tone="neutral",
            summary=f"群聊回复后表情补片当前未开启，不会补发表情{extra}",
            latency_ms=0,
            engine="skipped",
            skipped_reason="post_reply_sticker_disabled",
        )

    if has_bundle:
        if pref == "opt_out":
            return _card(
                module="post_reply_sticker",
                label=label,
                verdict="suppress_sticker",
                tone="silence",
                summary="意图包识别到用户拒收表情（sticker_pref_signal=opt_out），护栏拦截补发（不实际发送）",
                latency_ms=bundle_latency,
                engine="laya",
            )
        if posture in SUPPRESSED_TURN_POSTURES:
            return _card(
                module="post_reply_sticker",
                label=label,
                verdict="suppress_sticker",
                tone="silence",
                summary=f"当前交流姿态偏严肃或敏感（turn_posture={posture}），护栏拦截补发（不实际发送）",
                latency_ms=bundle_latency,
                engine="laya",
            )
        if send_prob <= 0.0:
            return _card(
                module="post_reply_sticker",
                label=label,
                verdict="suppress_sticker",
                tone="neutral",
                summary=f"护栏放行（posture={posture}），但触发概率设为 0%，不会补发（契合度阈值 {min_score:.2f}）",
                latency_ms=bundle_latency,
                engine="rules",
            )
        return _card(
            module="post_reply_sticker",
            label=label,
            verdict="allow_sticker",
            tone="allow",
            summary=(
                f"护栏放行（posture={posture}，pref={pref}）：回复后按最低契合度 {min_score:.2f}、"
                f"触发概率 {send_prob * 100:.0f}% 预览匹配（不实际发送）"
            ),
            latency_ms=bundle_latency,
            engine="laya",
        )

    started = perf_counter()
    tier1 = await evaluate_sticker_gate(user_text=text, engine="rules_only")
    elapsed = round((perf_counter() - started) * 1000)
    fallback = not_ready_reason or str(bundle_card.get("skipped_reason") or bundle_card.get("fallback_reason") or "")
    if not tier1.allow:
        return _card(
            module="post_reply_sticker",
            label=label,
            verdict="suppress_sticker",
            tone="silence",
            summary=f"0ms 规则护栏抑制补发（{tier1.reason}），未实际发送",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=fallback,
        )
    if send_prob <= 0.0:
        return _card(
            module="post_reply_sticker",
            label=label,
            verdict="suppress_sticker",
            tone="neutral",
            summary=f"触发概率设为 0%，不会补发（契合度阈值 {min_score:.2f}）",
            latency_ms=elapsed,
            engine="rules",
            fallback_reason=fallback,
        )
    return _card(
        module="post_reply_sticker",
        label=label,
        verdict="allow_sticker",
        tone="allow",
        summary=(
            f"意图包未就绪，0ms 规则暂放行：回复后按最低契合度 {min_score:.2f}、"
            f"触发概率 {send_prob * 100:.0f}% 预览匹配（不实际发送）"
        ),
        latency_ms=elapsed,
        engine="rules",
        fallback_reason=fallback,
    )


async def _run_temporal_recall_scope(
    service: LayaDecisionService,
    *,
    text: str,
    ready: bool,
    not_ready_reason: str,
    astrbot_context: Any = None,
) -> dict[str, Any]:
    """Zero-side-effect preview of the ``temporal_recall_scope`` bundle head."""
    label = "时间回溯跨度识别"
    started = perf_counter()
    if not ready:
        return _card(
            module="temporal_recall_scope",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="Laya 尚未就绪，时间回溯跨度识别跳过（回退记忆插件本地时间规则）",
            latency_ms=0,
            engine="skipped",
            skipped_reason=not_ready_reason,
        )
    question = compose_turn_intent_questions(
        scope_kind="private",
        include_temporal_recall_scope=True,
    ).get("temporal_recall_scope")
    if not isinstance(question, Mapping):
        return _card(
            module="temporal_recall_scope",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="当前意图包未注册时间回溯语义头，已跳过",
            latency_ms=0,
            engine="skipped",
            skipped_reason="temporal_recall_scope_unavailable",
        )
    questions = {"temporal_recall_scope": question}
    facts = {"scope_kind": "private", "message_kind": "text", "user_text": text}
    try:
        res = await service.classify_questions(
            render_turn_intent_state(facts, questions),
            questions,
            logical_source="dry_run_temporal_recall_scope",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        return _card(
            module="temporal_recall_scope",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="时间回溯跨度识别暂不可用，已安全跳过",
            latency_ms=round((perf_counter() - started) * 1000),
            engine="skipped",
            skipped_reason=str(getattr(error, "code", None) or type(error).__name__),
        )
    elapsed = round((perf_counter() - started) * 1000)
    if res.get("status") != "ok":
        return _card(
            module="temporal_recall_scope",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="时间回溯跨度识别跳过，回退本地时间解析",
            latency_ms=elapsed,
            engine="skipped",
            skipped_reason=str(res.get("reason") or "temporal_recall_scope_unavailable"),
        )
    answer = (res.get("answers") or {}).get("temporal_recall_scope") or {}
    choice = str(answer.get("choice") or "").strip()
    if choice not in TEMPORAL_RECALL_SCOPE_CHOICES:
        return _card(
            module="temporal_recall_scope",
            label=label,
            verdict="skipped",
            tone="neutral",
            summary="返回时间范围超出约定集合，已安全跳过",
            latency_ms=elapsed,
            engine="skipped",
            skipped_reason="laya_contract_invalid",
        )
    summary = _TEMPORAL_RECALL_SUMMARIES.get(choice, choice)
    if astrbot_context is not None and (
        callable(getattr(astrbot_context, "get_all_stars", None))
        or callable(getattr(astrbot_context, "get_registered_star", None))
    ):
        mc = memory_companion_laya_status(astrbot_context)
        if not mc.get("detected"):
            summary += "（未检测到 memory_companion 插件，实时对话暂不消费此时间窗）"
        elif mc.get("recall_gate_mode") in {"off", "rules_only"}:
            summary += f"（记忆插件当前门控为 {mc['recall_gate_mode']}，此处仅作 Laya 预览）"
    return _card(
        module="temporal_recall_scope",
        label=label,
        verdict=choice,
        tone="neutral" if choice == "none" else "allow",
        summary=summary,
        confidence=_extract_answer_confidence(answer),
        latency_ms=elapsed,
        engine="laya",
    )


async def _run_bundle_comparison(
    service: LayaDecisionService,
    *,
    text: str,
    scope_kind: str,
    ready: bool,
    not_ready_reason: str,
) -> dict[str, Any]:
    if not ready:
        empty_side = {
            "status": "skipped",
            "latency_ms": 0,
            "calls": 0,
            "heads": [],
            "answers": {},
            "fallback_reason": not_ready_reason,
        }
        return {
            "bundled": dict(empty_side),
            "split": dict(empty_side),
            "saved_calls": 0,
            "latency_delta_ms": 0,
        }

    # 1. Bundled single-pass call
    facts = {"scope_kind": scope_kind, "message_kind": "text", "user_text": text}
    questions = compose_turn_intent_questions(
        scope_kind=scope_kind,
        active_capabilities=("voice", "reactions", "image", "qq_reaction"),
        prior_closing_active=(scope_kind == "private"),
        has_recent_sticker=True,
    )
    bundled_started = perf_counter()
    bundled_answers: dict[str, str] = {}
    bundled_status = "ok"
    bundled_reason = ""
    try:
        res = await service.classify_questions(
            render_turn_intent_state(facts, questions),
            questions,
            logical_source="dry_run_compare_bundled",
            timeout_seconds=_DRY_RUN_TIMEOUT_SECONDS,
            allow_partial=True,
        )
        if res.get("status") == "ok":
            bundled_answers = {
                str(k): str(v) for k, v in (res.get("summary") or {}).items() if v is not None
            }
        else:
            bundled_status = str(res.get("status") or "skipped")
            bundled_reason = str(res.get("reason") or "")
    except Exception as error:
        bundled_status = "failed"
        bundled_reason = str(getattr(error, "code", None) or type(error).__name__)
    bundled_ms = round((perf_counter() - bundled_started) * 1000)

    # 2. Split sequential per-module calls (representing non-bundled round trips)
    split_started = perf_counter()
    split_answers: dict[str, str] = {}
    split_heads: list[str] = []
    split_calls = 0
    split_status = "ok"
    split_reason = ""

    split_cards = []
    if scope_kind == "private":
        split_heads = ["passive_cadence", "multimodal_gate", "private_closing"]
        split_cards.append(await _run_passive_cadence(service, text=text, scope_kind=scope_kind, ready=True, not_ready_reason=""))
        split_cards.append(await _run_multimodal_gate(service, text=text, ready=True, not_ready_reason=""))
        split_cards.append(await _run_private_closing(service, text=text, ready=True, not_ready_reason=""))
    else:
        split_heads = ["passive_cadence", "multimodal_gate", "group_wakeup_review"]
        split_cards.append(await _run_passive_cadence(service, text=text, scope_kind=scope_kind, ready=True, not_ready_reason=""))
        split_cards.append(await _run_multimodal_gate(service, text=text, ready=True, not_ready_reason=""))
        split_cards.append(await _run_group_wakeup_review(service, text=text, ready=True, not_ready_reason=""))

    for card in split_cards:
        if card["engine"] == "laya":
            split_calls += 1
        split_answers[card["module"]] = card["verdict"]
        if card["fallback_reason"] and not split_reason:
            split_reason = card["fallback_reason"]
    if split_calls == 0 and split_reason:
        split_status = "failed"
    split_ms = round((perf_counter() - split_started) * 1000)

    bundled_calls = 1 if bundled_status == "ok" else 0
    return {
        "bundled": {
            "status": bundled_status,
            "latency_ms": bundled_ms,
            "calls": bundled_calls,
            "heads": list(questions.keys()),
            "answers": bundled_answers,
            "fallback_reason": bundled_reason,
        },
        "split": {
            "status": split_status,
            "latency_ms": split_ms,
            "calls": split_calls,
            "heads": split_heads,
            "answers": split_answers,
            "fallback_reason": split_reason,
        },
        "saved_calls": max(0, split_calls - bundled_calls),
        "latency_delta_ms": split_ms - bundled_ms,
    }


async def run_laya_dry_run(
    store: LayaSettingsStore,
    *,
    text: str,
    scope_kind: str = "private",
    compare_bundle: bool = False,
    client_factory=LayaDecisionClient,
    astrbot_context=None,
    plugin_config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Run all scope-relevant Laya decision modules in zero-side-effect dry-run mode."""
    cleaned_text = str(text or "").strip()
    if not cleaned_text or len(cleaned_text) > 4000:
        raise ValueError("试测文本不能为空且不能超过 4000 字")
    scope = "group" if str(scope_kind or "").strip().lower() == "group" else "private"
    compare = bool(compare_bundle)

    # Read-only, breaker-isolated service: runtime=None, record_ledger=False,
    # and mutate_breaker=False guarantee 0 SQLite writes and 0 prod breaker impact.
    service = LayaDecisionService(
        store,
        runtime=None,
        origin_key=None,
        client_factory=client_factory,
        astrbot_context=astrbot_context,
        record_ledger=False,
        mutate_breaker=False,
    )
    values = store.raw()
    ready, not_ready_reason = _backend_ready(service, values)
    started = perf_counter()

    if scope == "private":
        coros = [
            _run_turn_intent_bundle(service, values, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_private_debounce(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_private_reply_decision(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_harassment_triage(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_passive_cadence(service, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_multimodal_gate(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_qq_reaction(service, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_private_closing(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_temporal_recall_scope(
                service,
                text=cleaned_text,
                ready=ready,
                not_ready_reason=not_ready_reason,
                astrbot_context=astrbot_context,
            ),
        ]
        modules = list(await asyncio.gather(*coros))
    else:
        bundle_result, wakeup_card, passive_card, multimodal_card, qq_card, repeat_card = await asyncio.gather(
            _evaluate_turn_intent_bundle(service, values, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_group_wakeup_review(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_passive_cadence(service, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_multimodal_gate(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
            _run_qq_reaction(service, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason),
            _run_group_repeat(service, text=cleaned_text, ready=ready, not_ready_reason=not_ready_reason),
        )
        bundle_card, bundle = bundle_result
        rhythm_card = _build_group_view_rhythm_card(
            text=cleaned_text,
            wakeup_card=wakeup_card,
            plugin_config=plugin_config,
            ready=ready,
            not_ready_reason=not_ready_reason,
        )
        sticker_card = await _build_post_reply_sticker_card(
            text=cleaned_text,
            bundle=bundle,
            bundle_card=bundle_card,
            plugin_config=plugin_config,
            ready=ready,
            not_ready_reason=not_ready_reason,
        )
        modules = [
            bundle_card,
            wakeup_card,
            passive_card,
            multimodal_card,
            qq_card,
            repeat_card,
            rhythm_card,
            sticker_card,
        ]
    comparison = (
        await _run_bundle_comparison(
            service, text=cleaned_text, scope_kind=scope, ready=ready, not_ready_reason=not_ready_reason,
        )
        if compare
        else None
    )
    total_ms = round((perf_counter() - started) * 1000)
    return {
        "scope_kind": scope,
        "text_preview": cleaned_text[:120],
        "mode": str(values.get("mode") or ""),
        "enabled": bool(values.get("enabled")),
        "total_latency_ms": total_ms,
        "modules": modules,
        "bundle_comparison": comparison,
    }
