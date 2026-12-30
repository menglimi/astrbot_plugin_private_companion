"""Persona-adaptive two-stage emotional afterglow state machine & cache-prefix constants.

Pure-domain module (zero AstrBot imports, zero static keyword lists).

Two-stage emotional afterglow:
- **Stage 1 (12–20m, 20m window)**: Triggered after a foreground reply carrying a
  structured JEV / LLM piggyback signal (``playful_tension``, ``unfinished_thought``,
  or ``warm_linger``) goes unanswered. Produces a 3–12 char light name-call +
  optional short voice knock (``gentle_call``). Ordinary proactive contacts never
  enter this machine, whatever their cadence posture.
- **Stage 2 (+25–45m after Stage 1 delivery, 20m window)**: When Stage 1 still receives
  no reply, escalates once to a softened callback referencing the unresolved remark
  with optional soul-profile-driven decoupled Pre-Poke (``afterglow_rejoin``).
- Strictly bounded to 2 stages; any new user message or ``/reset`` immediately cancels the state.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import inspect
import json
import logging
from typing import Any

from companion_v2.execution.models import stamp
from companion_v2.foundation.refs import normalize_utc
from companion_v2.role_work.soul_compiled_card import SoulCompiledCard, coerce_soul_compiled_card

from .rhythm import sample


logger = logging.getLogger(__name__)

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

AFTERGLOW_STAGE1_INSTRUCTION = (
    "【余温一阶·轻唤敲门】刚才聊完/拌嘴后隔了十来分钟对方没动静。"
    "只需极轻地唤一声对方称呼加停顿余音，或半句带体温的小试探（3–12字即可，留白不把话说满）；"
    "本轮允许语音时，2秒轻声语音敲门尤为自然。"
)

AFTERGLOW_STAGE2_INSTRUCTION = (
    "【余温二阶·软化回扣】刚才轻唤过一声仍没收到回音，顺着角色真实脾气自然软化，轻轻回扣刚才拌嘴或没说完的原话"
    "（10–35字即可，傲娇/黏人型可配一次轻戳带小嗔反问，点到即止，发完这次自然收手绝不连环催促）。"
)

AFTERGLOW_METADATA_PREFIX = "proactive.afterglow.v1:"
AFTERGLOW_CLASSIFY_CACHE_PREFIX = "proactive.afterglow_classified.v1:"
AFTERGLOW_SIGNALS = frozenset({"none", "playful_tension", "unfinished_thought", "warm_linger"})
ACTIVE_AFTERGLOW_SIGNALS = frozenset({"playful_tension", "unfinished_thought", "warm_linger"})
RELATIONSHIP_TURN_SIGNALS = frozenset({"none", "play", "repair"})


@dataclass(frozen=True)
class ForegroundTurnSignals:
    """Unified structured semantic classification for a completed private turn."""

    afterglow: str = "none"
    relationship_signals: tuple[str, ...] = ()
    classified: bool = False

STAGE1_DELAY_MIN_MINUTES = 12
STAGE1_DELAY_MAX_MINUTES = 20
STAGE2_DELAY_MIN_MINUTES = 25
STAGE2_DELAY_MAX_MINUTES = 45
AFTERGLOW_SLOT_WINDOW = timedelta(minutes=20)
AFTERGLOW_JEV_TIMEOUT_SECONDS = 1.6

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


@dataclass(frozen=True)
class PendingAfterglow:
    """Bounded two-stage emotional afterglow state for one private window."""

    stage: int  # 1 = light knock (12-20m), 2 = softened callback + pre-poke (+25-45m)
    signal: str  # playful_tension | unfinished_thought | warm_linger
    anchor_kind: str  # foreground_reply | proactive_contact
    anchor_id: str
    anchor_at: str
    opened_at: str
    expires_at: str
    anchor_excerpt: str = ""
    stage1_contact_id: str = ""
    stage1_delivered_at: str = ""
    cancel_on_inbound: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "stage": int(self.stage),
            "signal": self.signal,
            "anchor_kind": self.anchor_kind,
            "anchor_id": self.anchor_id,
            "anchor_at": self.anchor_at,
            "opened_at": self.opened_at,
            "expires_at": self.expires_at,
            "anchor_excerpt": self.anchor_excerpt[:120],
            "stage1_contact_id": self.stage1_contact_id,
            "stage1_delivered_at": self.stage1_delivered_at,
            "cancel_on_inbound": bool(self.cancel_on_inbound),
        }

    @classmethod
    def from_dict(cls, raw: Any) -> PendingAfterglow | None:
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except (TypeError, ValueError):
                return None
        if not isinstance(raw, Mapping):
            return None
        stage = raw.get("stage")
        if type(stage) is not int or stage not in (1, 2):
            return None
        signal = str(raw.get("signal") or "").strip()
        anchor_kind = str(raw.get("anchor_kind") or "").strip()
        anchor_id = str(raw.get("anchor_id") or "").strip()
        anchor_at = str(raw.get("anchor_at") or "").strip()
        opened_at = str(raw.get("opened_at") or "").strip()
        expires_at = str(raw.get("expires_at") or "").strip()
        if not (signal and anchor_kind and anchor_id and anchor_at and opened_at and expires_at):
            return None
        try:
            datetime.fromisoformat(anchor_at)
            datetime.fromisoformat(opened_at)
            datetime.fromisoformat(expires_at)
        except ValueError:
            return None
        return cls(
            stage=stage,
            signal=signal,
            anchor_kind=anchor_kind,
            anchor_id=anchor_id,
            anchor_at=anchor_at,
            opened_at=opened_at,
            expires_at=expires_at,
            anchor_excerpt=str(raw.get("anchor_excerpt") or "").strip()[:120],
            stage1_contact_id=str(raw.get("stage1_contact_id") or "").strip(),
            stage1_delivered_at=str(raw.get("stage1_delivered_at") or "").strip(),
            cancel_on_inbound=bool(raw.get("cancel_on_inbound", True)),
        )

    def is_superseded_by(self, last_input_at: str | datetime | None, *,
                         reset_at: str | datetime | None = None) -> bool:
        """True when a ``/reset`` passed the anchor or a user message arrived strictly after it."""
        anchor_dt = _utc_or_none(self.anchor_at)
        if anchor_dt is None:
            return False
        reset_dt = _utc_or_none(reset_at)
        if reset_dt is not None and reset_dt >= anchor_dt:
            return True
        if not self.cancel_on_inbound:
            return False
        input_dt = _utc_or_none(last_input_at)
        return input_dt is not None and input_dt > anchor_dt


def _utc_or_none(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        parsed = value if isinstance(value, datetime) else datetime.fromisoformat(str(value))
        return normalize_utc(parsed, field="afterglow time")
    except (TypeError, ValueError):
        return None


def parse_afterglow_signal(raw: Any) -> str:
    """Validate a structured LLM piggyback or JEV ``conversational_afterglow`` signal."""
    if isinstance(raw, Mapping):
        raw = raw.get("conversational_afterglow") or raw.get("afterglow_signal") or raw.get("signal")
    cleaned = str(raw or "").strip().lower()
    return cleaned if cleaned in AFTERGLOW_SIGNALS else "none"


def _deterministic_delay_minutes(seed_parts: list[Any], *, low: int, high: int) -> int:
    span = max(0, int(high) - int(low))
    if span == 0:
        return int(low)
    return int(low) + min(span, int(sample(seed_parts) * (span + 1)))


AFTERGLOW_JEV_HEAD = "conversational_afterglow"
RELATIONSHIP_JEV_HEAD = "relationship_anchor"
AFTERGLOW_LOGICAL_SOURCE = "proactive_afterglow"


def afterglow_jev_question() -> dict[str, Any]:
    """Laya / DecisionProvider ``choice`` question for foreground conversational afterglow."""
    return {
        "type": "choice",
        "instructions": (
            "判断刚才这轮私聊结束后的情绪余温：若对方接着沉默十来分钟，角色是否会留有自然的情绪余温想轻唤一声；"
            "严格只从给定选项中选一个。"
        ),
        "criteria": {
            "none": "普通事务问答、已明确道别/说去忙、或情绪平淡完全收尾，不需要后续轻唤。",
            "playful_tension": "双方刚拌嘴、嘴硬怼回、傲娇吃醋、赌气或带点暧昧拉扯/未消的小别扭。",
            "unfinished_thought": "话头明显没说完、角色刚抛出一句带悬念/想找对方待会儿的念头而对方未回应。",
            "warm_linger": "刚结束一段亲近撒娇或温柔表态，留有柔和的思念余温。",
        },
    }


def relationship_signal_jev_question() -> dict[str, Any]:
    """Laya / DecisionProvider ``choice`` question for grounded ``play`` / ``repair`` anchors."""
    return {
        "type": "choice",
        "instructions": (
            "判断刚才这轮私聊是否带有可供后续自然承接的玩梗打趣或摩擦修复锚点；严格只从给定选项中选一个。"
        ),
        "criteria": {
            "none": "普通日常聊天、信息问答或平淡收尾，没有明确玩梗/游戏契机，也没有摩擦误解。",
            "play": "双方刚互相打趣、玩梗、约玩游戏或轻松拌嘴，后续顺势打趣非常自然。",
            "repair": "用户明确表达不满、委屈、误会或指出角色刚说错话，后续需要温和承接修复。",
        },
    }


def _turn_state(user_text: str, assistant_text: str) -> dict[str, str] | None:
    user = " ".join(str(user_text or "").split())[:240]
    assistant = " ".join(str(assistant_text or "").split())[:240]
    if not user and not assistant:
        return None
    return {"last_user_message": user, "last_assistant_reply": assistant}


def _accepts_keyword(fn: Any, name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):
        return True
    return name in params or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values())


async def _resolve_afterglow_wait_budget(laya_service: Any, timeout_seconds: float) -> float:
    """Compute outer ``asyncio.wait_for`` budget without blocking the event loop.

    Unwraps ``LayaDecisionPort`` when present, reads settings off-loop, and
    combines primary + fallback effective timeout budgets (honoring the remote
    5.0s floor) so remote responses and fallback handoffs are never cut off early.
    """
    from companion_v2.decision.client import resolve_effective_timeout

    base = max(0.2, float(timeout_seconds))
    service = laya_service
    resolve_fn = getattr(service, "_resolve_service", None)
    if callable(resolve_fn):
        try:
            unwrapped = resolve_fn()
            if unwrapped is not None:
                service = unwrapped
        except Exception:
            pass

    store = getattr(service, "store", None)
    cfg = None
    raw_fn = getattr(store, "raw_fast", None)
    if not callable(raw_fn):
        raw_fn = getattr(store, "raw", None)
    if callable(raw_fn):
        try:
            cfg = await asyncio.to_thread(raw_fn)
        except Exception:
            cfg = None
    if not isinstance(cfg, Mapping):
        status_fn = getattr(service, "status", None)
        if callable(status_fn):
            try:
                status = await asyncio.to_thread(status_fn)
                if isinstance(status, Mapping):
                    cfg = status
            except Exception:
                cfg = None

    if isinstance(cfg, Mapping):
        try:
            parent = float(cfg.get("timeout_seconds") or base)
            mode = str(cfg.get("mode") or "").strip()
            primary_eff = resolve_effective_timeout(parent, base, mode=mode)
            fb_mode = str(cfg.get("fallback_mode") or "").strip()
            fb_pid = str(cfg.get("fallback_astrbot_provider_id") or "").strip()
            fb_endpoint = str(cfg.get("fallback_endpoint") or "").strip()
            total_eff = primary_eff
            if fb_mode or fb_pid or fb_endpoint:
                resolved_fb_mode = fb_mode or ("astrbot" if fb_pid else mode)
                fb_parent = float(cfg.get("fallback_timeout_seconds") or parent)
                fb_eff = resolve_effective_timeout(fb_parent, base, mode=resolved_fb_mode)
                total_eff = primary_eff + fb_eff
            return max(base, total_eff) + 0.5
        except Exception:
            pass
    return base + 0.4


async def _ask_laya_turn(laya_service: Any, questions: dict[str, dict[str, Any]],
                         state: dict[str, str], timeout_seconds: float) -> dict[str, str] | None:
    """One shared-prefix ``classify_questions`` batch (or per-head ``classify_choice``) on Laya.

    Returns ``None`` unless every head received a valid answer, so a disabled,
    skipped, failed or partial Laya response falls back instead of masquerading
    as a confident ``none``.
    """
    from .cadence import validate_choice_answer_float32_safe

    state_json = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    wait_budget = await _resolve_afterglow_wait_budget(laya_service, timeout_seconds)
    try:
        batch = getattr(laya_service, "classify_questions", None)
        if callable(batch):
            result = await asyncio.wait_for(
                batch(state_json, questions, logical_source=AFTERGLOW_LOGICAL_SOURCE,
                      timeout_seconds=timeout_seconds),
                timeout=wait_budget,
            )
            raw = result.get("answers") if isinstance(result, Mapping) and result.get("status") == "ok" else None
            if not isinstance(raw, Mapping):
                return None
            answers = {head: validate_choice_answer_float32_safe(raw.get(head), tuple(spec["criteria"]))
                       for head, spec in questions.items()}
        else:
            single = getattr(laya_service, "classify_choice", None)
            if not callable(single):
                return None
            extra = {"logical_source": AFTERGLOW_LOGICAL_SOURCE} if _accepts_keyword(single, "logical_source") else {}
            results = await asyncio.wait_for(asyncio.gather(*(
                single(head, spec, state_json, allowed_choices=tuple(spec["criteria"]),
                       timeout_seconds=timeout_seconds, **extra)
                for head, spec in questions.items())), timeout=wait_budget)
            answers = {
                head: (validate_choice_answer_float32_safe({"choice": res.get("choice")}, tuple(spec["criteria"]))
                       if isinstance(res, Mapping) and res.get("status") == "ok" else None)
                for (head, spec), res in zip(questions.items(), results)
            }
    except asyncio.CancelledError:
        raise
    except Exception as err:
        logger.debug("Afterglow JEV Laya classify skipped: %s", type(err).__name__)
        return None
    return answers if all(answers.values()) else None


async def _ask_provider_turn(provider: Any, questions: dict[str, dict[str, Any]],
                             state: dict[str, str], timeout_seconds: float) -> dict[str, str] | None:
    """Host DecisionProvider fallback with ``dict`` state, typed choice questions and float32 tolerance."""
    from companion_v2.decision.client import REMOTE_DECISION_MIN_TIMEOUT_SECONDS
    from .cadence import _ask_astrbot_decision_provider

    effective_timeout = max(float(timeout_seconds), REMOTE_DECISION_MIN_TIMEOUT_SECONDS) + 0.5
    choices = await asyncio.gather(*(
        _ask_astrbot_decision_provider(provider, head, spec, state,
                                       allowed_choices=tuple(spec["criteria"]),
                                       timeout_seconds=effective_timeout)
        for head, spec in questions.items()))
    answers = dict(zip(questions, choices))
    return answers if all(answers.values()) else None


async def _classify_turn(questions: dict[str, dict[str, Any]], state: dict[str, str], *,
                         laya_service: Any, decision_provider: Any,
                         timeout_seconds: float) -> dict[str, str] | None:
    answers = None
    if laya_service is not None:
        answers = await _ask_laya_turn(laya_service, questions, state, timeout_seconds)
    if answers is None and decision_provider is not None:
        answers = await _ask_provider_turn(decision_provider, questions, state, timeout_seconds)
    return answers


async def detect_foreground_afterglow_jev(
    *,
    user_text: str,
    assistant_text: str,
    laya_service: Any = None,
    decision_provider: Any = None,
    timeout_seconds: float = AFTERGLOW_JEV_TIMEOUT_SECONDS,
) -> str:
    """Classify foreground turn emotional afterglow via JEV/Laya without static wordlists."""
    state = _turn_state(user_text, assistant_text)
    if state is None:
        return "none"
    answers = await _classify_turn(
        {AFTERGLOW_JEV_HEAD: afterglow_jev_question()}, state,
        laya_service=laya_service, decision_provider=decision_provider, timeout_seconds=timeout_seconds,
    )
    return answers[AFTERGLOW_JEV_HEAD] if answers else "none"


async def detect_relationship_signal_jev(
    *,
    user_text: str,
    assistant_text: str,
    laya_service: Any = None,
    decision_provider: Any = None,
    timeout_seconds: float = AFTERGLOW_JEV_TIMEOUT_SECONDS,
) -> tuple[str, ...]:
    """Classify grounded ``play`` / ``repair`` semantic anchor via JEV/Laya without static wordlists."""
    state = _turn_state(user_text, assistant_text)
    if state is None:
        return ()
    answers = await _classify_turn(
        {RELATIONSHIP_JEV_HEAD: relationship_signal_jev_question()}, state,
        laya_service=laya_service, decision_provider=decision_provider, timeout_seconds=timeout_seconds,
    )
    choice = answers[RELATIONSHIP_JEV_HEAD] if answers else "none"
    return (choice,) if choice in ("play", "repair") else ()


async def classify_foreground_turn_signals(
    *,
    user_text: str,
    assistant_text: str,
    laya_service: Any = None,
    decision_provider: Any = None,
    timeout_seconds: float = AFTERGLOW_JEV_TIMEOUT_SECONDS,
) -> ForegroundTurnSignals:
    """Classify afterglow and relationship anchors for one completed foreground turn.

    Both questions share one Laya batch; a non-``ok`` Laya answer falls back to the
    host DecisionProvider. ``classified`` is ``True`` only for a real, complete
    answer so callers never cache a degraded ``none`` or erase existing signals.
    """
    state = _turn_state(user_text, assistant_text)
    if state is None:
        return ForegroundTurnSignals(classified=True)
    answers = await _classify_turn(
        {AFTERGLOW_JEV_HEAD: afterglow_jev_question(), RELATIONSHIP_JEV_HEAD: relationship_signal_jev_question()},
        state, laya_service=laya_service, decision_provider=decision_provider, timeout_seconds=timeout_seconds,
    )
    if answers is None:
        return ForegroundTurnSignals()
    afterglow = answers[AFTERGLOW_JEV_HEAD]
    relationship = answers[RELATIONSHIP_JEV_HEAD]
    merged = {relationship} if relationship in ("play", "repair") else set()
    if afterglow == "playful_tension":
        merged.add("play")
    return ForegroundTurnSignals(afterglow=afterglow, relationship_signals=tuple(sorted(merged)), classified=True)


def reset_boundary_at(runtime: Any, scope: Any) -> str | None:
    """The window's latest ``/reset`` timestamp, which invalidates any older afterglow anchor."""
    if runtime is None or scope is None:
        return None
    from companion_v2.conversation.reset import boundary
    from companion_v2.execution.models import TaskError
    from companion_v2.storage.runtime import StorageOpenError

    try:
        saved = boundary(runtime, scope)
    except (StorageOpenError, TaskError):
        raise
    except (AttributeError, TypeError, ValueError):
        return None
    return saved.get("reset_at") if isinstance(saved, Mapping) else None


def dedupe_contexts(contexts, fallback=None) -> tuple[Any, ...]:
    """Deduplicate contexts by ``context.key`` (falling back to ``id``) without requiring hashability."""
    seen: set[Any] = set()
    result: list[Any] = []
    for ctx in (contexts or ()):
        if ctx is None:
            continue
        ident = getattr(ctx, "key", None) or id(ctx)
        if ident not in seen:
            seen.add(ident)
            result.append(ctx)
    if result:
        return tuple(result)
    return (fallback,) if fallback is not None else ()


class AfterglowStateStore:
    """Pure-domain SQLite ``runtime_metadata`` persistence for two-stage emotional afterglow."""

    def __init__(self, runtime) -> None:
        self.runtime = runtime

    @staticmethod
    def _key(context_key: str) -> str:
        return f"{AFTERGLOW_METADATA_PREFIX}{context_key}"

    @staticmethod
    def _classify_key(context_key: str) -> str:
        return f"{AFTERGLOW_CLASSIFY_CACHE_PREFIX}{context_key}"

    def get(self, context_key: str) -> PendingAfterglow | None:
        if self.runtime is None or not context_key:
            return None
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._key(context_key),),
        )
        if row is None:
            return None
        return PendingAfterglow.from_dict(row["value"])

    def save(self, context_key: str, state: PendingAfterglow) -> None:
        if self.runtime is None or not context_key:
            return
        payload = json.dumps(state.to_dict(), ensure_ascii=False, separators=(",", ":"))
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (self._key(context_key), payload),
            )

    def live(self, context, *, at: datetime, last_input_at: str | datetime | None = None,
             clear_dead: bool = True) -> PendingAfterglow | None:
        """The pending afterglow while unexpired and not superseded by user input or ``/reset``.

        Every reader (scheduler, rhythm corridors, validation, dashboard) shares this
        single liveness rule; writers may also clear a dead state in passing.
        """
        key = getattr(context, "key", "")
        state = self.get(key)
        if state is None:
            return None
        expires = _utc_or_none(state.expires_at)
        reset_at = reset_boundary_at(self.runtime, getattr(context, "scope", None))
        if expires is None or at >= expires or state.is_superseded_by(last_input_at, reset_at=reset_at):
            if clear_dead:
                self.clear(key)
            return None
        return state

    def live_for_group(
        self,
        contexts,
        *,
        at: datetime,
        last_input_at: str | datetime | None = None,
        clear_dead: bool = True,
    ) -> tuple[str, PendingAfterglow] | None:
        """Return ``(owner_key, state)`` for the freshest live afterglow across linked contexts."""
        best: tuple[datetime, int, str, PendingAfterglow] | None = None
        seen: set[str] = set()
        for ctx in contexts or ():
            key = getattr(ctx, "key", "")
            if not key or key in seen:
                continue
            seen.add(key)
            state = self.live(ctx, at=at, last_input_at=last_input_at, clear_dead=clear_dead)
            if state is None:
                continue
            anchor_dt = _utc_or_none(state.anchor_at) or datetime.min.replace(tzinfo=timezone.utc)
            if best is None or (anchor_dt, state.stage) > (best[0], best[1]):
                best = (anchor_dt, state.stage, key, state)
        if best is None:
            return None
        return best[2], best[3]

    def clear(self, context_key: str) -> None:
        if self.runtime is None or not context_key:
            return
        with self.runtime.transaction() as connection:
            connection.execute(
                "DELETE FROM runtime_metadata WHERE key = ?",
                (self._key(context_key),),
            )

    def last_classified_turn(self, context_key: str) -> tuple[str, str] | None:
        if self.runtime is None or not context_key:
            return None
        row = self.runtime.read_one(
            "SELECT value FROM runtime_metadata WHERE key = ?",
            (self._classify_key(context_key),),
        )
        if row is None:
            return None
        try:
            doc = json.loads(row["value"])
        except (TypeError, ValueError):
            return None
        if isinstance(doc, Mapping) and isinstance(doc.get("turn_id"), str):
            return doc["turn_id"], parse_afterglow_signal(doc.get("signal"))
        return None

    def mark_turn_classified(self, context_key: str, turn_id: str, signal: str) -> None:
        if self.runtime is None or not context_key or not turn_id:
            return
        payload = json.dumps(
            {"turn_id": str(turn_id), "signal": parse_afterglow_signal(signal)},
            ensure_ascii=False,
            separators=(",", ":"),
        )
        with self.runtime.transaction() as connection:
            connection.execute(
                "INSERT INTO runtime_metadata(key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (self._classify_key(context_key), payload),
            )

    def record_foreground_signal(
        self,
        context_key: str,
        *,
        anchor_id: str,
        anchor_at: datetime | str,
        signal: Any,
        anchor_excerpt: str = "",
    ) -> PendingAfterglow | None:
        """Register Stage-1 light-knock (12-20m) from a structured semantic signal."""
        parsed = parse_afterglow_signal(signal)
        if parsed not in ACTIVE_AFTERGLOW_SIGNALS:
            self.clear(context_key)
            return None
        anchor_dt = (
            normalize_utc(anchor_at, field="afterglow anchor time")
            if isinstance(anchor_at, datetime)
            else normalize_utc(datetime.fromisoformat(str(anchor_at)), field="afterglow anchor time")
        )
        delay = _deterministic_delay_minutes(
            [context_key, anchor_id, "afterglow-stage1-delay"],
            low=STAGE1_DELAY_MIN_MINUTES,
            high=STAGE1_DELAY_MAX_MINUTES,
        )
        opened = anchor_dt + timedelta(minutes=delay)
        expires = opened + AFTERGLOW_SLOT_WINDOW
        state = PendingAfterglow(
            stage=1,
            signal=parsed,
            anchor_kind="foreground_reply",
            anchor_id=str(anchor_id),
            anchor_at=stamp(anchor_dt),
            opened_at=stamp(opened),
            expires_at=stamp(expires),
            anchor_excerpt=" ".join(str(anchor_excerpt or "").split())[:120],
            cancel_on_inbound=True,
        )
        self.save(context_key, state)
        return state

    def advance_after_delivery(
        self,
        context_key: str,
        *,
        contact_id: str,
        delivered_at: datetime | str,
        origin: Mapping[str, Any] | None = None,
        body_excerpt: str = "",
    ) -> PendingAfterglow | None:
        """Driven only by the two-stage machine: Stage-1 delivery -> Stage 2 (+25-45m), Stage-2 clears.

        Ordinary contacts (including ``gentle_call`` cadence postures) never enter the
        machine; their single soft revisit stays with the reservoir-governed
        ``_followup_candidate``.
        """
        stage = afterglow_stage_of(origin)
        if stage == 2:
            self.clear(context_key)
            return None
        if stage != 1:
            return None
        delivered_dt = (
            normalize_utc(delivered_at, field="afterglow delivery time")
            if isinstance(delivered_at, datetime)
            else normalize_utc(datetime.fromisoformat(str(delivered_at)), field="afterglow delivery time")
        )
        existing = self.get(context_key)
        followup = origin.get("followup_event") if isinstance(origin, Mapping) else None
        preserved_excerpt = (
            (followup.get("anchor_excerpt") if isinstance(followup, Mapping) else "")
            or (existing.anchor_excerpt if existing is not None else "")
            or body_excerpt
        )
        preserved_signal = (
            (followup.get("afterglow_signal") if isinstance(followup, Mapping) else "")
            or (existing.signal if existing is not None else "")
            or "unfinished_thought"
        )
        delay = _deterministic_delay_minutes(
            [context_key, contact_id, "afterglow-stage2-delay"],
            low=STAGE2_DELAY_MIN_MINUTES,
            high=STAGE2_DELAY_MAX_MINUTES,
        )
        opened = delivered_dt + timedelta(minutes=delay)
        expires = opened + AFTERGLOW_SLOT_WINDOW
        stage2 = PendingAfterglow(
            stage=2,
            signal=str(preserved_signal),
            anchor_kind="proactive_contact",
            anchor_id=str(contact_id),
            anchor_at=stamp(delivered_dt),
            opened_at=stamp(opened),
            expires_at=stamp(expires),
            anchor_excerpt=" ".join(str(preserved_excerpt or "").split())[:120],
            stage1_contact_id=str(contact_id),
            stage1_delivered_at=stamp(delivered_dt),
            cancel_on_inbound=True,
        )
        self.save(context_key, stage2)
        return stage2


def analyze_persona_proactive_profile(
    role_instruction: str | None = None,
    *,
    soul_card: SoulCompiledCard | Mapping | None = None,
    soul_profile: Any = None,
) -> PersonaProactiveProfile:
    """Derive a persona cadence profile from ``SoulCompiledCard`` or ``PersonaSoulProfile``.

    Priority:
    1. Compiled ``SoulCompiledCard`` (SHA-256 cached, negation-safe).
    2. ``PersonaSoulProfile`` from ``PersonaSoulProfileStore`` (manual / llm / compiled_card
       or explicit expressive/reserved traits), fixing the bug where an empty
       ``SoulCardCache`` silently forced ``prefers_pre_poke=False`` for expressive roles.
    3. Safe neutral ``warm`` fallback without raw regex keyword matching.
    """
    _ = role_instruction  # Kept for signature compatibility; compilation owns persona analysis.
    card = coerce_soul_compiled_card(soul_card) if soul_card is not None else None
    if card is not None:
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

    if soul_profile is not None:
        style_fn = getattr(soul_profile, "proactive_style", None)
        if callable(style_fn):
            style = str(style_fn() or "warm")
            clingy = float(getattr(soul_profile, "clinginess", 0.0) or 0.0) >= 0.62
            tsundere = float(getattr(soul_profile, "tsundere", 0.0) or 0.0) >= 0.52
            playful = float(getattr(soul_profile, "humor_edge", 0.0) or 0.0) >= 0.66
            poke_aff = float(getattr(soul_profile, "poke_affinity", 0.0) or 0.0)
            if style == "reserved":
                return PersonaProactiveProfile(
                    style="reserved",
                    reserved=True,
                    allows_unanswered_afterglow=False,
                    prefers_pre_poke=False,
                    afterglow_pre_poke_chance=0.0,
                )
            if style == "expressive":
                prefers_poke = bool(
                    (callable(getattr(soul_profile, "prefers_pre_poke", None)) and soul_profile.prefers_pre_poke())
                    or poke_aff >= 0.45
                )
                chance_fn = getattr(soul_profile, "afterglow_pre_poke_chance", None)
                chance = float(chance_fn()) if callable(chance_fn) else 0.55
                if prefers_poke and chance <= 0.0:
                    chance = 0.50
                return PersonaProactiveProfile(
                    style="expressive",
                    clingy=clingy,
                    playful=playful,
                    tsundere=tsundere,
                    reserved=False,
                    allows_unanswered_afterglow=True,
                    prefers_pre_poke=prefers_poke,
                    afterglow_pre_poke_chance=min(0.75, chance),
                )
            return PersonaProactiveProfile(
                style="warm",
                allows_unanswered_afterglow=True,
                prefers_pre_poke=False,
                afterglow_pre_poke_chance=0.0,
            )

    return PersonaProactiveProfile(
        style="warm",
        allows_unanswered_afterglow=True,
        prefers_pre_poke=False,
        afterglow_pre_poke_chance=0.0,
    )


def afterglow_stage_of(origin: object) -> int:
    """Return ``1`` or ``2`` when origin belongs to a two-stage emotional afterglow, else ``0``."""
    if not isinstance(origin, Mapping):
        return 0
    raw = origin.get("afterglow_stage")
    if type(raw) is int and raw in (1, 2):
        return raw
    followup = origin.get("followup_event")
    if isinstance(followup, Mapping):
        nested = followup.get("afterglow_stage")
        if type(nested) is int and nested in (1, 2):
            return nested
    return 0


def is_unanswered_afterglow(origin: object) -> bool:
    """True when a proactive opportunity is a persona-adaptive unanswered afterglow follow-up."""
    if not isinstance(origin, Mapping):
        return False
    if origin.get("unanswered_afterglow") is True:
        return True
    if afterglow_stage_of(origin) in (1, 2):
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
