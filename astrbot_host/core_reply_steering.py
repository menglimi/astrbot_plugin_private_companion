"""Pre-first-token real-time steering (safe mid-flight supplement interrupt).

Clean-room state machine and cancellation handle inspired by structured agent
interrupt signals and checkpoint guardrails. When a user sends a follow-up
supplement while the assistant is still waiting for the first visible token or
deep-thinking, the in-flight request can be cancelled via ``abort_signal`` and
re-executed once with the merged input.

Three non-negotiable safety guardrails:
1. **First-bubble lock**: Once the first visible outbound bubble begins
   delivering (or has been delivered) to the platform
   (``first_bubble_emitted == True``), no later message may interrupt the
   in-flight stream; it defers cleanly to the next turn.
2. **Side-effect barrier**: Reuses ``core_reply_tool_execution.py``'s persisted
   ``runtime_metadata`` and ``SideEffect`` barrier. Once any irreversible
   side-effect tool (image generation/delivery, outbound message, poke,
   calendar write, external device/network action, etc.) has started or
   committed in the current turn, steering is permanently locked out.
3. **Single-turn interrupt cap (``max_interrupts = 1``)**: At most one
   pre-first-token interrupt is permitted per logical turn so rapid multi-user
   or burst follow-ups in busy group chats can never cause livelock starvation.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
import json
import logging
import threading
import time
from typing import Any
import weakref

from companion_v2.conversation.external_tools import CORE_TOOL_KIND_PREFIX
from companion_v2.execution.models import SideEffect

from .core_reply import CORE_REPLY_CONTEXT_EXTRA
from .core_reply_tracking import CORE_REPLY_TRACKING_EXTRA

logger = logging.getLogger(__name__)

STEERING_CONFIG_KEY = "conversation.runtime.pre_first_token_steering_enabled"
STEERING_SCHEMA_PATH = "runtime.pre_first_token_steering_enabled"
STEERING_CONTEXT_EXTRA = "_companion_v2_pre_first_token_steering"
_CORE_REPLY_CONTEXT_EXTRA = CORE_REPLY_CONTEXT_EXTRA
_CORE_REPLY_TRACKING_EXTRA = CORE_REPLY_TRACKING_EXTRA

DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED = True
DEFAULT_MAX_INTERRUPTS = 1

IRREVERSIBLE_EFFECT_VALUES = frozenset({"committed", "unknown"})
ACTIVE_TOOL_STATES = frozenset({"running", "succeeded", "unknown"})

STEERING_SEARCH_ALIASES: tuple[str, ...] = (
    "首字发出前实时补话打断",
    "实时打断",
    "思考中补话",
    "steering",
    "中途改口",
    "首字前打断",
    "补话合并",
    "pre_first_token_steering_enabled",
    STEERING_CONFIG_KEY,
    STEERING_SCHEMA_PATH,
)

STEERING_SCHEMA_METADATA: dict[str, Any] = {
    "canonical_key": STEERING_CONFIG_KEY,
    "schema_path": STEERING_SCHEMA_PATH,
    "description": "首字发出前实时补话打断",
    "hint": (
        "默认开启。角色还在思考、尚未发出第 1 条可见气泡且未执行不可逆副作用工具时，"
        "若当前对话者或群内显式 @ 补发新消息，自动取消在途旧请求并将新补充无缝合并重跑一次"
        "（单轮最多打断 1 次防活锁）；一旦首泡开始发送或已执行发图/发消息/戳一戳/写日历等副作用工具则绝不打断，"
        "顺延为下一轮自然补充。"
    ),
    "type": "bool",
    "default": DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED,
    "search_aliases": list(STEERING_SEARCH_ALIASES),
}


class SteeringPhase(str, Enum):
    WAITING_FIRST_TOKEN = "waiting_first_token"
    INTERRUPTED = "interrupted"
    FIRST_BUBBLE_EMITTED = "first_bubble_emitted"
    SIDE_EFFECT_LOCKED = "side_effect_locked"
    COMPLETED = "completed"


class SteeringBlockReason(str, Enum):
    NONE = "allowed"
    DISABLED = "steering_disabled"
    NO_ACTIVE_TURN = "no_active_turn"
    SAME_EVENT = "same_event"
    FIRST_BUBBLE_EMITTED = "first_bubble_emitted"
    SIDE_EFFECT_TOOL_EXECUTED = "side_effect_tool_executed"
    MAX_INTERRUPTS_REACHED = "max_interrupts_reached"
    UNRELATED_SENDER = "unrelated_sender"
    EMPTY_SUPPLEMENT = "empty_supplement"
    ALREADY_INTERRUPTED = "already_interrupted"
    TURN_COMPLETED = "turn_completed"


@dataclass(frozen=True)
class SteeringSupplement:
    text: str
    sender_id: str = ""
    event_id: str = ""
    explicit_mention_bot: bool = False
    received_at: float = 0.0
    event: Any = None


class SteeringInterruptedError(Exception):
    """Raised when an active pre-first-token stream/task is cleanly steered."""

    def __init__(
        self,
        *,
        turn_id: str = "",
        reason: str = "supplement_arrived",
        supplement: SteeringSupplement | None = None,
        interrupt_count: int = 1,
    ) -> None:
        super().__init__(f"turn {turn_id or 'unknown'} interrupted before first bubble: {reason}")
        self.turn_id = turn_id
        self.reason = reason
        self.supplement = supplement
        self.interrupt_count = interrupt_count


@dataclass(frozen=True)
class SteeringDecision:
    interrupted: bool
    block_reason: SteeringBlockReason
    defer_to_next_turn: bool
    turn_id: str = ""
    interrupt_count: int = 0
    max_interrupts: int = DEFAULT_MAX_INTERRUPTS
    merged_text: str = ""
    supplement: SteeringSupplement | None = None
    aborted_event: Any = None
    side_effect_actions: tuple[str, ...] = ()
    previous_handle: SteeringTurnHandle | None = None


def resolve_pre_first_token_steering_enabled(
    config: Any = None,
    *,
    prepared: Mapping[str, Any] | None = None,
    snapshot: Any = None,
) -> bool:
    """Resolve ``conversation.runtime.pre_first_token_steering_enabled`` with safe defaults."""
    if isinstance(prepared, Mapping):
        for key in (STEERING_CONFIG_KEY, "pre_first_token_steering_enabled"):
            value = prepared.get(key)
            if isinstance(value, bool):
                return value

    values = getattr(snapshot, "values", snapshot)
    if isinstance(values, Mapping):
        for key in (STEERING_CONFIG_KEY, STEERING_SCHEMA_PATH, "pre_first_token_steering_enabled"):
            value = values.get(key)
            if isinstance(value, bool):
                return value

    if isinstance(config, Mapping):
        direct = config.get(STEERING_CONFIG_KEY)
        if isinstance(direct, bool):
            return direct
        direct_schema = config.get(STEERING_SCHEMA_PATH)
        if isinstance(direct_schema, bool):
            return direct_schema
        conversation_cfg = config.get("conversation")
        if isinstance(conversation_cfg, Mapping):
            conv_runtime = conversation_cfg.get("runtime")
            if isinstance(conv_runtime, Mapping):
                nested = conv_runtime.get("pre_first_token_steering_enabled")
                if isinstance(nested, bool):
                    return nested
        runtime_cfg = config.get("runtime")
        if isinstance(runtime_cfg, Mapping):
            value = runtime_cfg.get("pre_first_token_steering_enabled")
            if isinstance(value, bool):
                return value
        direct_flat = config.get("pre_first_token_steering_enabled")
        if isinstance(direct_flat, bool):
            return direct_flat

    return DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED


def is_irreversible_side_effect(side_effect: Any) -> bool:
    """Return True if *side_effect* represents a non-NONE ``SideEffect``."""
    if side_effect is None:
        return False
    if isinstance(side_effect, SideEffect):
        return side_effect is not SideEffect.NONE
    if isinstance(side_effect, str):
        normalized = side_effect.strip().lower()
        return bool(normalized) and normalized != SideEffect.NONE.value
    value = getattr(side_effect, "value", None)
    if isinstance(value, str):
        normalized = value.strip().lower()
        return bool(normalized) and normalized != SideEffect.NONE.value
    return False


def _provider_json_side_effect(provider_json: Any) -> str:
    if not isinstance(provider_json, str) or not provider_json.strip():
        return ""
    try:
        parsed = json.loads(provider_json)
    except (TypeError, ValueError):
        return ""
    if not isinstance(parsed, Mapping):
        return ""
    raw = parsed.get("side_effect")
    if isinstance(raw, str):
        return raw.strip().lower()
    definition = parsed.get("definition")
    if isinstance(definition, Mapping) and isinstance(definition.get("side_effect"), str):
        return definition["side_effect"].strip().lower()
    return ""


def _row_trips_side_effect_barrier(row: Mapping[str, Any], providers: Mapping[str, Any] | None = None) -> bool:
    effect = str(row.get("effect") or "none").strip().lower()
    if effect in IRREVERSIBLE_EFFECT_VALUES:
        return True
    if effect == "not_committed":
        return False
    state = str(row.get("state") or "").strip().lower()
    if state not in ACTIVE_TOOL_STATES:
        return False
    provider_effect = _provider_json_side_effect(row.get("provider_json"))
    if is_irreversible_side_effect(provider_effect):
        return True
    action = str(row.get("action") or "").strip()
    if action and isinstance(providers, Mapping):
        provider = providers.get(action)
        descriptor = getattr(provider, "descriptor", None)
        if is_irreversible_side_effect(getattr(descriptor, "side_effect", None)):
            return True
    return False


def has_executed_side_effect_tool(
    runtime: Any = None,
    *,
    origin_key: str = "",
    turn_id: str = "",
    tool_executor: Any = None,
) -> tuple[bool, tuple[str, ...]]:
    """Inspect ``core_reply_tool_execution.py``'s side-effect barrier for ``(origin_key, turn_id)``.

    Returns ``(blocked, actions)`` where ``blocked`` is True if any irreversible
    side-effect tool has started, committed, or entered an uncertain state in
    this turn. Pure read-only tools (``SideEffect.NONE`` / ``effect == "none"``)
    and pre-dispatch failures (``effect == "not_committed"``) do not trip the
    barrier.
    """
    actions: list[str] = []
    providers = getattr(tool_executor, "providers", None)
    if not isinstance(providers, Mapping):
        providers = None
    effective_runtime = runtime if runtime is not None else getattr(tool_executor, "runtime", None)

    if tool_executor is not None and turn_id:
        sessions = getattr(tool_executor, "_sessions", None)
        if isinstance(sessions, Mapping):
            for invocation_id, session in tuple(sessions.items()):
                sess_turn = str(getattr(session, "turn_id", "") or "")
                sess_origin = str(getattr(getattr(session, "context", None), "key", "") or "")
                if sess_turn != turn_id:
                    continue
                if origin_key and sess_origin and sess_origin != origin_key:
                    continue
                row = None
                reader = getattr(tool_executor, "_row", None)
                if callable(reader):
                    try:
                        row = reader(invocation_id)
                    except Exception:
                        row = None
                if isinstance(row, Mapping) and _row_trips_side_effect_barrier(row, providers):
                    action = str(row.get("action") or invocation_id)
                    if action not in actions:
                        actions.append(action)

    read_all = getattr(effective_runtime, "read_all", None)
    if callable(read_all) and turn_id:
        try:
            if origin_key:
                rows = read_all(
                    """SELECT value FROM runtime_metadata
                    WHERE key LIKE ?
                      AND json_extract(value, '$.origin_key') = ?
                      AND json_extract(value, '$.turn_id') = ?""",
                    (CORE_TOOL_KIND_PREFIX + "%", origin_key, turn_id),
                )
            else:
                rows = read_all(
                    """SELECT value FROM runtime_metadata
                    WHERE key LIKE ?
                      AND json_extract(value, '$.turn_id') = ?""",
                    (CORE_TOOL_KIND_PREFIX + "%", turn_id),
                )
        except Exception:
            rows = ()
        for record in rows or ():
            raw_value = record["value"] if isinstance(record, Mapping) else getattr(record, "value", None)
            if not isinstance(raw_value, str):
                try:
                    raw_value = record[0]
                except Exception:
                    continue
            try:
                parsed = json.loads(raw_value)
            except (TypeError, ValueError):
                continue
            if not isinstance(parsed, Mapping):
                continue
            if _row_trips_side_effect_barrier(parsed, providers):
                action = str(parsed.get("action") or parsed.get("invocation_id") or "side_effect_tool")
                if action not in actions:
                    actions.append(action)

    return bool(actions), tuple(actions)


class SteeringAbortSignal:
    """Thread-safe, idempotent cancellation handle for an in-flight turn."""

    def __init__(self, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._aborted = False
        self._reason = ""
        self._supplement: SteeringSupplement | None = None
        self._aborted_at: float | None = None
        self._callbacks: list[Callable[[], Any]] = []
        self._waiters: list[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = []

    @property
    def aborted(self) -> bool:
        return self._aborted

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def supplement(self) -> SteeringSupplement | None:
        return self._supplement

    @property
    def aborted_at(self) -> float | None:
        return self._aborted_at

    def is_set(self) -> bool:
        return self._aborted

    def add_cancel_callback(self, callback: Callable[[], Any]) -> None:
        if not callable(callback):
            return
        invoke_now = False
        with self._lock:
            if self._aborted:
                invoke_now = True
            else:
                self._callbacks.append(callback)
        if invoke_now:
            try:
                callback()
            except Exception:
                logger.debug("[CompanionV2] Steering 取消回调执行异常", exc_info=True)

    def interrupt(
        self,
        reason: str = "supplement_arrived",
        *,
        supplement: SteeringSupplement | None = None,
    ) -> bool:
        """Signal cancellation once; invoke registered callbacks and wake async waiters."""
        with self._lock:
            if self._aborted:
                return False
            self._aborted = True
            self._reason = str(reason or "supplement_arrived")
            self._supplement = supplement
            self._aborted_at = self._clock()
            callbacks = tuple(self._callbacks)
            waiters = tuple(self._waiters)
            self._callbacks.clear()
            self._waiters.clear()

        for loop, waiter in waiters:
            try:
                if loop.is_closed():
                    continue
                try:
                    running_loop = asyncio.get_running_loop()
                except RuntimeError:
                    running_loop = None
                if running_loop is loop:
                    waiter.set()
                else:
                    loop.call_soon_threadsafe(waiter.set)
            except Exception:
                pass

        for callback in callbacks:
            try:
                callback()
            except Exception:
                logger.debug("[CompanionV2] Steering 中断回调异常", exc_info=True)
        return True

    async def wait(self) -> None:
        if self._aborted:
            return
        loop = asyncio.get_running_loop()
        waiter = asyncio.Event()
        with self._lock:
            if self._aborted:
                return
            self._waiters.append((loop, waiter))
        await waiter.wait()

    def raise_if_aborted(self, *, turn_id: str = "", interrupt_count: int = 1) -> None:
        if self._aborted:
            raise SteeringInterruptedError(
                turn_id=turn_id,
                reason=self._reason or "supplement_arrived",
                supplement=self._supplement,
                interrupt_count=interrupt_count,
            )


def merge_steering_input(
    initial_text: str,
    supplements: Sequence[SteeringSupplement],
) -> str:
    """Seamlessly combine original user text with arrived steering supplement(s)."""
    parts: list[str] = []
    seen_event_ids: set[str] = set()
    base = str(initial_text or "").strip()
    if base:
        parts.append(base)
    for item in supplements:
        eid = str(item.event_id or "").strip()
        if eid and eid in seen_event_ids:
            continue
        if eid:
            seen_event_ids.add(eid)
        text = str(item.text or "").strip()
        if text:
            parts.append(text)
    return "\n".join(parts)


@dataclass
class SteeringTurnHandle:
    """Live checkpoint state for one logical turn before first visible output."""

    session_key: str
    turn_id: str
    channel: str = "private"
    speaker_id: str = ""
    origin_key: str = ""
    initial_text: str = ""
    event: Any = None
    event_id: str = ""
    initial_mentioned: bool = False
    primary_quote_anchor_id: str = ""
    enabled: bool = DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED
    max_interrupts: int = DEFAULT_MAX_INTERRUPTS
    interrupt_count: int = 0
    first_bubble_emitted: bool = False
    side_effect_tool_executed: bool = False
    side_effect_actions: list[str] = field(default_factory=list)
    phase: SteeringPhase = SteeringPhase.WAITING_FIRST_TOKEN
    supplements: list[SteeringSupplement] = field(default_factory=list)
    deferred_supplements: list[SteeringSupplement] = field(default_factory=list)
    abort_signal: SteeringAbortSignal = field(default_factory=SteeringAbortSignal)
    owner_task: asyncio.Task[Any] | None = None
    runtime: Any = None
    tool_executor: Any = None
    created_at: float = 0.0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False, compare=False)
    _coordinator_ref: Any = field(default=None, repr=False, compare=False)

    @property
    def merged_text(self) -> str:
        return merge_steering_input(self.initial_text, self.supplements)

    def matches_sender(self, sender_id: str, *, explicit_mention_bot: bool = False) -> bool:
        """Strictly isolate group steering to the active speaker; never allow cross-speaker hijacking."""
        normalized_incoming = str(sender_id or "").strip()
        normalized_owner = str(self.speaker_id or "").strip()
        if normalized_owner and normalized_incoming:
            return normalized_incoming == normalized_owner
        if not normalized_owner:
            return self.channel == "private"
        return False

    def _event_already_emitted_bubble(self) -> bool:
        core = _event_core_dict(self.event)
        if isinstance(core, Mapping):
            if core.get("_steering_first_bubble_emitted") is True:
                return True
            try:
                if int(core.get("send_attempts", 0) or 0) > 0:
                    return True
                if int(core.get("send_returns", 0) or 0) > 0:
                    return True
            except (TypeError, ValueError):
                pass
        tracking = _event_tracking_dict(self.event)
        if isinstance(tracking, Mapping):
            try:
                if int(tracking.get("send_attempts", 0) or 0) > 0:
                    return True
                if int(tracking.get("send_returns", 0) or 0) > 0:
                    return True
                if int(tracking.get("unknown_sends", 0) or 0) > 0:
                    return True
            except (TypeError, ValueError):
                pass
        return False

    def claim_first_bubble(self) -> bool:
        """Atomically lock ``first_bubble_emitted=True`` right before sending bubble #1.

        Returns ``False`` if the turn was already interrupted by steering so the
        caller must suppress emission (guaranteeing 0 duplicate bubbles).
        """
        with self._lock:
            if self.phase is SteeringPhase.INTERRUPTED or self.abort_signal.aborted:
                return False
            self.first_bubble_emitted = True
            if self.phase is SteeringPhase.WAITING_FIRST_TOKEN:
                self.phase = SteeringPhase.FIRST_BUBBLE_EMITTED
        core = _event_core_dict(self.event)
        if isinstance(core, dict):
            core["_steering_first_bubble_emitted"] = True
        return True

    def mark_first_bubble_emitted(self) -> bool:
        """Record that bubble #1 has started delivering or was delivered."""
        return self.claim_first_bubble()

    def mark_side_effect_tool_executed(
        self,
        action: str = "",
        *,
        side_effect: Any = None,
        effect: str | None = None,
    ) -> bool:
        """Trip Guardrail 2 when an irreversible side-effect tool runs."""
        if side_effect is not None or effect is not None:
            effect_norm = str(effect or "none").strip().lower()
            if not is_irreversible_side_effect(side_effect) and effect_norm not in IRREVERSIBLE_EFFECT_VALUES:
                return False
        with self._lock:
            self.side_effect_tool_executed = True
            label = str(action or "side_effect_tool").strip() or "side_effect_tool"
            if label not in self.side_effect_actions:
                self.side_effect_actions.append(label)
            if self.phase is SteeringPhase.WAITING_FIRST_TOKEN:
                self.phase = SteeringPhase.SIDE_EFFECT_LOCKED
        core = _event_core_dict(self.event)
        if isinstance(core, dict):
            core["_steering_side_effect_locked"] = True
        return True

    def has_side_effect_barrier(
        self,
        *,
        runtime: Any = None,
        tool_executor: Any = None,
    ) -> tuple[bool, tuple[str, ...]]:
        """Check in-memory flag AND ``core_reply_tool_execution.py`` persisted barrier."""
        with self._lock:
            in_memory = self.side_effect_tool_executed
            recorded = tuple(self.side_effect_actions)
        if in_memory:
            return True, recorded
        blocked, actions = has_executed_side_effect_tool(
            runtime if runtime is not None else self.runtime,
            origin_key=self.origin_key,
            turn_id=self.turn_id,
            tool_executor=tool_executor if tool_executor is not None else self.tool_executor,
        )
        if blocked:
            with self._lock:
                self.side_effect_tool_executed = True
                for act in actions:
                    if act not in self.side_effect_actions:
                        self.side_effect_actions.append(act)
                if self.phase is SteeringPhase.WAITING_FIRST_TOKEN:
                    self.phase = SteeringPhase.SIDE_EFFECT_LOCKED
                return True, tuple(self.side_effect_actions)
        return False, ()

    def mark_completed(self) -> None:
        with self._lock:
            if self.phase is not SteeringPhase.INTERRUPTED:
                self.phase = SteeringPhase.COMPLETED


def _event_core_dict(event: Any) -> dict[str, Any] | None:
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    try:
        core = getter(_CORE_REPLY_CONTEXT_EXTRA)
    except Exception:
        return None
    return core if isinstance(core, dict) else None


def _event_tracking_dict(event: Any) -> dict[str, Any] | None:
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if not callable(getter):
        return None
    try:
        tracking = getter(_CORE_REPLY_TRACKING_EXTRA)
    except Exception:
        return None
    return tracking if isinstance(tracking, dict) else None


def attach_steering_handle(event: Any, handle: SteeringTurnHandle | None) -> SteeringTurnHandle | None:
    """Attach *handle* to *event* extras (and core dict if already initialized)."""
    if event is None or handle is None:
        return handle
    setter = getattr(event, "set_extra", None)
    if callable(setter):
        try:
            setter(STEERING_CONTEXT_EXTRA, handle)
        except Exception:
            pass
    core = _event_core_dict(event)
    if isinstance(core, dict):
        core["steering_handle"] = handle
    return handle


def get_steering_handle(event: Any) -> SteeringTurnHandle | None:
    """Retrieve the active ``SteeringTurnHandle`` associated with *event*, if any."""
    if isinstance(event, SteeringTurnHandle):
        return event
    if event is None:
        return None
    getter = getattr(event, "get_extra", None)
    if callable(getter):
        try:
            direct = getter(STEERING_CONTEXT_EXTRA)
            if isinstance(direct, SteeringTurnHandle):
                return direct
        except Exception:
            pass
    core = _event_core_dict(event)
    if isinstance(core, Mapping):
        direct = core.get("steering_handle")
        if isinstance(direct, SteeringTurnHandle):
            return direct
        prepared = core.get("prepared")
        if isinstance(prepared, Mapping):
            from_prepared = prepared.get("steering_handle")
            if isinstance(from_prepared, SteeringTurnHandle):
                return from_prepared
    return None


def is_steering_aborted(event: Any) -> bool:
    """Return True when *event* (or handle) has been interrupted by pre-first-token steering."""
    handle = get_steering_handle(event)
    if handle is not None and (handle.abort_signal.aborted or handle.phase is SteeringPhase.INTERRUPTED):
        return True
    core = _event_core_dict(event)
    return isinstance(core, Mapping) and core.get("_steering_aborted") is True


def claim_steering_first_bubble(event: Any) -> bool:
    """Atomically lock Guardrail 1 before delivering bubble #1.

    Returns ``False`` when the turn was already interrupted by steering, telling
    the caller to abort delivery so zero duplicate bubbles are sent.
    """
    handle = get_steering_handle(event)
    if handle is not None:
        return handle.claim_first_bubble()
    core = _event_core_dict(event)
    if isinstance(core, dict):
        if core.get("_steering_aborted") is True:
            return False
        core["_steering_first_bubble_emitted"] = True
    return True


def mark_steering_first_bubble_emitted(event: Any) -> bool:
    """Mark bubble #1 as emitting/emitted on *event* or its steering handle."""
    return claim_steering_first_bubble(event)


def mark_steering_side_effect_executed(
    event: Any,
    action: str = "",
    *,
    side_effect: Any = None,
    effect: str | None = None,
    tool_name: str = "",
) -> bool:
    """Mark an irreversible side-effect tool execution on *event*'s steering handle."""
    resolved_action = str(action or tool_name or "").strip()
    handle = get_steering_handle(event)
    if handle is None:
        return False
    return handle.mark_side_effect_tool_executed(
        resolved_action,
        side_effect=side_effect,
        effect=effect,
    )


def finish_steering_turn(
    event_or_handle: Any,
    *,
    coordinator: PreFirstTokenSteeringCoordinator | None = None,
) -> bool:
    """Idempotently release the active steering handle attached to *event_or_handle*."""
    handle = get_steering_handle(event_or_handle)
    if handle is None:
        return False
    owner = coordinator
    if owner is None:
        ref = getattr(handle, "_coordinator_ref", None)
        owner = ref() if callable(ref) else None
    if owner is not None and callable(getattr(owner, "finish_turn", None)):
        owner.finish_turn(handle.session_key, handle=handle)
    else:
        handle.mark_completed()
    return True


def apply_steered_merged_text_to_event(event: Any, merged_text: str) -> bool:
    """Update *event*'s plain text with merged steering input while preserving media/mentions."""
    text = str(merged_text or "").strip()
    if event is None or not text:
        return False
    updated = False
    if hasattr(event, "message_str"):
        try:
            event.message_str = text
            updated = True
        except Exception:
            pass
    message_obj = getattr(event, "message_obj", None)
    if message_obj is not None:
        if hasattr(message_obj, "message_str"):
            try:
                message_obj.message_str = text
                updated = True
            except Exception:
                pass
        raw_parts = getattr(message_obj, "message", None)
        if isinstance(raw_parts, list):
            try:
                new_parts: list[Any] = []
                plain_written = False
                for part in raw_parts:
                    ptype = getattr(getattr(part, "type", None), "value", getattr(part, "type", None))
                    if ptype == "Plain" or type(part).__name__ == "Plain":
                        if not plain_written:
                            part.text = text
                            new_parts.append(part)
                            plain_written = True
                    else:
                        new_parts.append(part)
                if not plain_written:
                    from astrbot.core.message.components import Plain

                    new_parts.append(Plain(text=text))
                message_obj.message = new_parts
                updated = True
            except Exception:
                pass
    return updated


async def _close_async_generator(generator: Any) -> None:
    aclose = getattr(generator, "aclose", None)
    if callable(aclose):
        try:
            await aclose()
        except BaseException:
            pass


async def iter_stream_with_steering(
    generator: AsyncIterator[Any],
    handle: SteeringTurnHandle | None,
) -> AsyncIterator[Any]:
    """Yield chunks from *generator*, racing pre-first-bubble waits against ``abort_signal``.

    Once ``handle.first_bubble_emitted`` flips to ``True`` (Guardrail 1), stops
    racing ``abort_signal`` completely so remaining bubbles stream with zero
    task overhead and can never be interrupted.
    """
    if handle is None:
        async for chunk in generator:
            yield chunk
        return

    aiter = generator.__aiter__()
    while True:
        if handle.first_bubble_emitted:
            async for chunk in aiter:
                yield chunk
            return

        if handle.abort_signal.aborted or handle.phase is SteeringPhase.INTERRUPTED:
            await _close_async_generator(aiter)
            handle.abort_signal.raise_if_aborted(
                turn_id=handle.turn_id,
                interrupt_count=max(1, handle.interrupt_count),
            )

        next_task: asyncio.Task[Any] = asyncio.create_task(aiter.__anext__())
        abort_task: asyncio.Task[Any] = asyncio.create_task(handle.abort_signal.wait())
        try:
            done, _pending = await asyncio.wait(
                (next_task, abort_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if abort_task in done and not handle.first_bubble_emitted:
                if not next_task.done():
                    next_task.cancel()
                    try:
                        await next_task
                    except (asyncio.CancelledError, StopAsyncIteration, Exception):
                        pass
                else:
                    # Drain any exception from an already-completed next_task.
                    try:
                        next_task.result()
                    except (asyncio.CancelledError, StopAsyncIteration, Exception):
                        pass
                await _close_async_generator(aiter)
                handle.abort_signal.raise_if_aborted(
                    turn_id=handle.turn_id,
                    interrupt_count=max(1, handle.interrupt_count),
                )
            else:
                if not abort_task.done():
                    abort_task.cancel()
                    try:
                        await abort_task
                    except asyncio.CancelledError:
                        pass
                try:
                    chunk = next_task.result()
                except StopAsyncIteration:
                    return
                yield chunk
        except BaseException:
            for pending_task in (next_task, abort_task):
                if not pending_task.done():
                    pending_task.cancel()
                    try:
                        await pending_task
                    except (asyncio.CancelledError, StopAsyncIteration, Exception):
                        pass
            raise


@dataclass(frozen=True)
class SteeredExecutionResult:
    """Outcome of executing a turn with pre-first-token steering enabled."""

    result: Any
    merged_text: str
    attempts: int
    interrupt_count: int
    merged_supplements: tuple[SteeringSupplement, ...]
    deferred_supplements: tuple[SteeringSupplement, ...]
    final_handle: SteeringTurnHandle


def _cancel_runner_best_effort(event: Any) -> None:
    if event is None:
        return
    try:
        from .core_reply import abort_core_reply_runner
        abort_core_reply_runner(event)
    except Exception:
        logger.debug("[CompanionV2] Steering 停止底层 runner 降级忽略", exc_info=True)


class PreFirstTokenSteeringCoordinator:
    """Session-scoped coordinator enforcing the three non-interrupt guardrails."""

    def __init__(
        self,
        *,
        runtime: Any = None,
        max_interrupts: int = DEFAULT_MAX_INTERRUPTS,
        enabled_resolver: Callable[[], bool] | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if type(max_interrupts) is not int or max_interrupts < 0:
            raise ValueError("max_interrupts must be a non-negative integer")
        self._runtime = runtime
        self._max_interrupts = max_interrupts
        self._enabled_resolver = enabled_resolver
        self._clock = clock
        self._lock = threading.Lock()
        self._active: dict[str, SteeringTurnHandle] = {}
        self._pending_reruns: dict[str, tuple[SteeringTurnHandle, str, Any, float]] = {}
        self._closed = False

    @property
    def max_interrupts(self) -> int:
        return self._max_interrupts

    def is_enabled(self) -> bool:
        if callable(self._enabled_resolver):
            try:
                resolved = self._enabled_resolver()
                if isinstance(resolved, bool):
                    return resolved
            except Exception:
                pass
        return DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED

    @staticmethod
    def _current_task() -> asyncio.Task[Any] | None:
        try:
            return asyncio.current_task()
        except RuntimeError:
            return None

    def begin_turn(
        self,
        session_key: str,
        *,
        turn_id: str,
        channel: str = "private",
        speaker_id: str = "",
        initial_text: str = "",
        origin_key: str = "",
        event: Any = None,
        event_id: str = "",
        initial_mentioned: bool = False,
        primary_quote_anchor_id: str = "",
        enabled: bool | None = None,
        max_interrupts: int | None = None,
        interrupt_count: int = 0,
        carried_supplements: Sequence[SteeringSupplement] = (),
        carried_deferred: Sequence[SteeringSupplement] = (),
        tool_executor: Any = None,
        owner_task: asyncio.Task[Any] | None = None,
    ) -> SteeringTurnHandle:
        key = str(session_key or "").strip()
        if not key:
            raise ValueError("session_key must be non-empty")
        resolved_enabled = self.is_enabled() if enabled is None else bool(enabled)
        cap = self._max_interrupts if max_interrupts is None else max(0, int(max_interrupts))
        resolved_anchor = str(primary_quote_anchor_id or event_id or "").strip()
        handle = SteeringTurnHandle(
            session_key=key,
            turn_id=str(turn_id or ""),
            channel="group" if str(channel or "").strip().lower() == "group" else "private",
            speaker_id=str(speaker_id or "").strip(),
            origin_key=str(origin_key or key),
            initial_text=str(initial_text or ""),
            event=event,
            event_id=str(event_id or ""),
            initial_mentioned=bool(initial_mentioned),
            primary_quote_anchor_id=resolved_anchor,
            enabled=resolved_enabled,
            max_interrupts=cap,
            interrupt_count=max(0, int(interrupt_count or 0)),
            supplements=list(carried_supplements),
            deferred_supplements=list(carried_deferred),
            abort_signal=SteeringAbortSignal(clock=self._clock),
            owner_task=owner_task if owner_task is not None else self._current_task(),
            runtime=self._runtime,
            tool_executor=tool_executor,
            created_at=self._clock(),
            _coordinator_ref=weakref.ref(self),
        )
        with self._lock:
            if not self._closed:
                self._active[key] = handle
                if interrupt_count == 0 and not carried_supplements:
                    self._pending_reruns.pop(key, None)
        attach_steering_handle(event, handle)
        return handle

    def begin_rerun(
        self,
        previous_handle: SteeringTurnHandle,
        *,
        event: Any = None,
        event_id: str = "",
        owner_task: asyncio.Task[Any] | None = None,
        tool_executor: Any = None,
    ) -> SteeringTurnHandle:
        """Start the merged rerun while preserving ``interrupt_count`` (Guardrail 3)."""
        with previous_handle._lock:
            carried_supplements = tuple(previous_handle.supplements)
            carried_deferred = tuple(previous_handle.deferred_supplements)
            interrupt_count = previous_handle.interrupt_count
        return self.begin_turn(
            previous_handle.session_key,
            turn_id=previous_handle.turn_id,
            channel=previous_handle.channel,
            speaker_id=previous_handle.speaker_id,
            initial_text=previous_handle.initial_text,
            origin_key=previous_handle.origin_key,
            event=event if event is not None else previous_handle.event,
            event_id=event_id or previous_handle.event_id,
            initial_mentioned=bool(previous_handle.initial_mentioned),
            primary_quote_anchor_id=previous_handle.primary_quote_anchor_id or previous_handle.event_id,
            enabled=previous_handle.enabled,
            max_interrupts=previous_handle.max_interrupts,
            interrupt_count=interrupt_count,
            carried_supplements=carried_supplements,
            carried_deferred=carried_deferred,
            tool_executor=tool_executor if tool_executor is not None else previous_handle.tool_executor,
            owner_task=owner_task,
        )

    def active_turn(self, session_key: str) -> SteeringTurnHandle | None:
        key = str(session_key or "").strip()
        if not key:
            return None
        with self._lock:
            if self._closed:
                return None
            return self._active.get(key)

    def has_active_turn(self, session_key: str) -> bool:
        handle = self.active_turn(session_key)
        return handle is not None and handle.phase is SteeringPhase.WAITING_FIRST_TOKEN

    def consume_pending_rerun(
        self,
        session_key: str,
        *,
        event_id: str = "",
        event: Any = None,
        max_age_seconds: float = 30.0,
    ) -> SteeringTurnHandle | None:
        """Consume an interrupted turn handle waiting to hand off into ``begin_rerun``."""
        key = str(session_key or "").strip()
        if not key:
            return None
        now_ts = self._clock()
        norm_event_id = str(event_id or "").strip()
        with self._lock:
            if self._closed:
                return None
            entry = self._pending_reruns.get(key)
            if entry is None:
                return None
            handle, expected_event_id, expected_event, recorded_at = entry
            if max_age_seconds > 0 and (now_ts - recorded_at) > max_age_seconds:
                self._pending_reruns.pop(key, None)
                return None
            if expected_event is not None and event is not None and expected_event is not event:
                if not (expected_event_id and norm_event_id and expected_event_id == norm_event_id):
                    return None
            elif expected_event_id and norm_event_id and expected_event_id != norm_event_id:
                return None
            self._pending_reruns.pop(key, None)
            return handle

    def finish_event_turn(self, event: Any) -> bool:
        """Idempotently release the steering handle attached to *event*."""
        return finish_steering_turn(event, coordinator=self)

    def finish_turn(
        self,
        session_key: str,
        *,
        turn_id: str | None = None,
        handle: SteeringTurnHandle | None = None,
    ) -> None:
        key = str(session_key or "").strip()
        if not key:
            return
        with self._lock:
            current = self._active.get(key)
            if current is None:
                return
            if handle is not None and current is not handle:
                return
            if turn_id is not None and current.turn_id != turn_id:
                return
            self._active.pop(key, None)
        current.mark_completed()

    def try_interrupt(
        self,
        session_key: str,
        *,
        sender_id: str,
        text: str,
        event_id: str = "",
        explicit_mention_bot: bool = False,
        event: Any = None,
        tool_executor: Any = None,
        cancel_runner: bool = True,
    ) -> SteeringDecision:
        """Evaluate all guardrails and atomically interrupt an eligible pre-first-token turn."""
        handle = self.active_turn(session_key)
        if handle is None:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.NO_ACTIVE_TURN,
                defer_to_next_turn=False,
            )

        incoming_text = str(text or "").strip()
        supplement = SteeringSupplement(
            text=incoming_text,
            sender_id=str(sender_id or "").strip(),
            event_id=str(event_id or "").strip(),
            explicit_mention_bot=bool(explicit_mention_bot),
            received_at=self._clock(),
            event=event,
        )

        if event is not None and handle.event is event:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.SAME_EVENT,
                defer_to_next_turn=False,
                turn_id=handle.turn_id,
                interrupt_count=handle.interrupt_count,
                max_interrupts=handle.max_interrupts,
                merged_text=handle.merged_text,
            )
        if supplement.event_id and handle.event_id and supplement.event_id == handle.event_id:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.SAME_EVENT,
                defer_to_next_turn=False,
                turn_id=handle.turn_id,
                interrupt_count=handle.interrupt_count,
                max_interrupts=handle.max_interrupts,
                merged_text=handle.merged_text,
            )

        if not handle.enabled:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.DISABLED,
                defer_to_next_turn=True,
                turn_id=handle.turn_id,
                interrupt_count=handle.interrupt_count,
                max_interrupts=handle.max_interrupts,
                merged_text=handle.merged_text,
                supplement=supplement,
            )

        if not incoming_text:
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.EMPTY_SUPPLEMENT,
                defer_to_next_turn=False,
                turn_id=handle.turn_id,
                interrupt_count=handle.interrupt_count,
                max_interrupts=handle.max_interrupts,
                merged_text=handle.merged_text,
            )

        if not handle.matches_sender(supplement.sender_id, explicit_mention_bot=supplement.explicit_mention_bot):
            return SteeringDecision(
                interrupted=False,
                block_reason=SteeringBlockReason.UNRELATED_SENDER,
                defer_to_next_turn=True,
                turn_id=handle.turn_id,
                interrupt_count=handle.interrupt_count,
                max_interrupts=handle.max_interrupts,
                merged_text=handle.merged_text,
                supplement=supplement,
            )

        # Query persisted core_reply_tool_execution barrier BEFORE entering the lock
        # so SQLite reads never contend with state transitions.
        side_effect_blocked, side_effect_actions = handle.has_side_effect_barrier(
            tool_executor=tool_executor,
        )

        aborted_event = None
        owner_task_to_cancel: asyncio.Task[Any] | None = None
        current_task = self._current_task()

        with handle._lock:
            if handle.phase is SteeringPhase.COMPLETED:
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.TURN_COMPLETED,
                    defer_to_next_turn=True,
                    turn_id=handle.turn_id,
                    interrupt_count=handle.interrupt_count,
                    max_interrupts=handle.max_interrupts,
                    merged_text=handle.merged_text,
                    supplement=supplement,
                )

            # Guardrail 1: First bubble emitted or emitting -> NEVER interrupt.
            if (
                handle.first_bubble_emitted
                or handle.phase is SteeringPhase.FIRST_BUBBLE_EMITTED
                or handle._event_already_emitted_bubble()
            ):
                handle.first_bubble_emitted = True
                if handle.phase is SteeringPhase.WAITING_FIRST_TOKEN:
                    handle.phase = SteeringPhase.FIRST_BUBBLE_EMITTED
                handle.deferred_supplements.append(supplement)
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.FIRST_BUBBLE_EMITTED,
                    defer_to_next_turn=True,
                    turn_id=handle.turn_id,
                    interrupt_count=handle.interrupt_count,
                    max_interrupts=handle.max_interrupts,
                    merged_text=handle.merged_text,
                    supplement=supplement,
                )

            # Guardrail 2: Irreversible side-effect tool executed -> NEVER interrupt.
            if (
                side_effect_blocked
                or handle.side_effect_tool_executed
                or handle.phase is SteeringPhase.SIDE_EFFECT_LOCKED
            ):
                handle.side_effect_tool_executed = True
                for act in side_effect_actions:
                    if act not in handle.side_effect_actions:
                        handle.side_effect_actions.append(act)
                if handle.phase is SteeringPhase.WAITING_FIRST_TOKEN:
                    handle.phase = SteeringPhase.SIDE_EFFECT_LOCKED
                handle.deferred_supplements.append(supplement)
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.SIDE_EFFECT_TOOL_EXECUTED,
                    defer_to_next_turn=True,
                    turn_id=handle.turn_id,
                    interrupt_count=handle.interrupt_count,
                    max_interrupts=handle.max_interrupts,
                    merged_text=handle.merged_text,
                    supplement=supplement,
                    side_effect_actions=tuple(handle.side_effect_actions),
                )

            # Guardrail 3: Single-turn interrupt cap (max_interrupts = 1) -> NEVER livelock.
            if handle.interrupt_count >= handle.max_interrupts:
                handle.deferred_supplements.append(supplement)
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.MAX_INTERRUPTS_REACHED,
                    defer_to_next_turn=True,
                    turn_id=handle.turn_id,
                    interrupt_count=handle.interrupt_count,
                    max_interrupts=handle.max_interrupts,
                    merged_text=handle.merged_text,
                    supplement=supplement,
                )

            if handle.phase is SteeringPhase.INTERRUPTED or handle.abort_signal.aborted:
                handle.deferred_supplements.append(supplement)
                return SteeringDecision(
                    interrupted=False,
                    block_reason=SteeringBlockReason.ALREADY_INTERRUPTED,
                    defer_to_next_turn=True,
                    turn_id=handle.turn_id,
                    interrupt_count=handle.interrupt_count,
                    max_interrupts=handle.max_interrupts,
                    merged_text=handle.merged_text,
                    supplement=supplement,
                )

            # All three guardrails cleared: atomically claim the interrupt!
            handle.phase = SteeringPhase.INTERRUPTED
            handle.interrupt_count += 1
            handle.supplements.append(supplement)
            merged_text = handle.merged_text
            interrupt_count = handle.interrupt_count
            max_interrupts = handle.max_interrupts
            aborted_event = handle.event
            if (
                handle.owner_task is not None
                and handle.owner_task is not current_task
                and not handle.owner_task.done()
            ):
                owner_task_to_cancel = handle.owner_task

        with self._lock:
            if not self._closed:
                self._pending_reruns[handle.session_key] = (
                    handle,
                    supplement.event_id,
                    supplement.event,
                    self._clock(),
                )

        core = _event_core_dict(aborted_event)
        if isinstance(core, dict):
            core["_steering_aborted"] = True
            core["_steering_merged_text"] = merged_text

        handle.abort_signal.interrupt("supplement_arrived", supplement=supplement)
        if cancel_runner and aborted_event is not None:
            _cancel_runner_best_effort(aborted_event)
        if owner_task_to_cancel is not None:
            try:
                owner_task_to_cancel.cancel()
            except Exception:
                logger.debug("[CompanionV2] Steering 取消在途任务失败", exc_info=True)

        logger.info(
            "[CompanionV2] 触发首字前实时补话打断 session=%s turn_id=%s channel=%s interrupts=%d/%d mention=%s",
            handle.session_key,
            handle.turn_id,
            handle.channel,
            interrupt_count,
            max_interrupts,
            supplement.explicit_mention_bot,
        )
        return SteeringDecision(
            interrupted=True,
            block_reason=SteeringBlockReason.NONE,
            defer_to_next_turn=False,
            turn_id=handle.turn_id,
            interrupt_count=interrupt_count,
            max_interrupts=max_interrupts,
            merged_text=merged_text,
            supplement=supplement,
            aborted_event=aborted_event,
            previous_handle=handle,
        )

    async def execute_steered_turn(
        self,
        session_key: str,
        *,
        turn_id: str,
        channel: str = "private",
        speaker_id: str = "",
        initial_text: str = "",
        origin_key: str = "",
        event: Any = None,
        event_id: str = "",
        enabled: bool | None = None,
        max_interrupts: int | None = None,
        tool_executor: Any = None,
        attempt_fn: Callable[[str, SteeringTurnHandle], Awaitable[Any]],
        on_attempt_interrupted: Callable[[SteeringTurnHandle], Any] | None = None,
    ) -> SteeredExecutionResult:
        """Run *attempt_fn* with automatic pre-first-token abort and single merged rerun.

        Guarantees:
        - Cancels and cleanly awaits teardown of an interrupted attempt before
          starting the merged rerun (zero lingering partial tools).
        - Never emits duplicate bubbles (any emission attempt after abort is
          rejected by ``claim_first_bubble()``).
        - Preserves ``interrupt_count`` across the rerun so ``max_interrupts=1``
          strictly prevents livelock under rapid bursts.
        """
        handle = self.begin_turn(
            session_key,
            turn_id=turn_id,
            channel=channel,
            speaker_id=speaker_id,
            initial_text=initial_text,
            origin_key=origin_key,
            event=event,
            event_id=event_id,
            enabled=enabled,
            max_interrupts=max_interrupts,
            tool_executor=tool_executor,
        )
        attempts = 0
        try:
            while True:
                attempts += 1
                merged_input = handle.merged_text
                attempt_task = asyncio.create_task(attempt_fn(merged_input, handle))
                handle.owner_task = attempt_task
                handle.abort_signal.add_cancel_callback(
                    lambda t=attempt_task: t.cancel() if not t.done() else None
                )
                try:
                    result = await attempt_task
                except (SteeringInterruptedError, asyncio.CancelledError):
                    if not (handle.abort_signal.aborted or handle.phase is SteeringPhase.INTERRUPTED):
                        raise
                    if callable(on_attempt_interrupted):
                        maybe_coro = on_attempt_interrupted(handle)
                        if asyncio.iscoroutine(maybe_coro) or hasattr(maybe_coro, "__await__"):
                            await maybe_coro
                    handle = self.begin_rerun(handle, tool_executor=tool_executor)
                    continue

                if handle.abort_signal.aborted or handle.phase is SteeringPhase.INTERRUPTED:
                    if not handle.first_bubble_emitted:
                        if callable(on_attempt_interrupted):
                            maybe_coro = on_attempt_interrupted(handle)
                            if asyncio.iscoroutine(maybe_coro) or hasattr(maybe_coro, "__await__"):
                                await maybe_coro
                        handle = self.begin_rerun(handle, tool_executor=tool_executor)
                        continue

                handle.mark_completed()
                return SteeredExecutionResult(
                    result=result,
                    merged_text=handle.merged_text,
                    attempts=attempts,
                    interrupt_count=handle.interrupt_count,
                    merged_supplements=tuple(handle.supplements),
                    deferred_supplements=tuple(handle.deferred_supplements),
                    final_handle=handle,
                )
        finally:
            self.finish_turn(session_key, handle=handle)

    def close(self) -> None:
        with self._lock:
            self._closed = True
            active = tuple(self._active.values())
            self._active.clear()
            self._pending_reruns.clear()
        for handle in active:
            handle.mark_completed()


__all__ = [
    "DEFAULT_MAX_INTERRUPTS",
    "DEFAULT_PRE_FIRST_TOKEN_STEERING_ENABLED",
    "IRREVERSIBLE_EFFECT_VALUES",
    "STEERING_CONFIG_KEY",
    "STEERING_CONTEXT_EXTRA",
    "STEERING_SCHEMA_METADATA",
    "STEERING_SCHEMA_PATH",
    "STEERING_SEARCH_ALIASES",
    "PreFirstTokenSteeringCoordinator",
    "SteeredExecutionResult",
    "SteeringAbortSignal",
    "SteeringBlockReason",
    "SteeringDecision",
    "SteeringInterruptedError",
    "SteeringPhase",
    "SteeringSupplement",
    "SteeringTurnHandle",
    "apply_steered_merged_text_to_event",
    "attach_steering_handle",
    "claim_steering_first_bubble",
    "finish_steering_turn",
    "get_steering_handle",
    "has_executed_side_effect_tool",
    "is_irreversible_side_effect",
    "is_steering_aborted",
    "iter_stream_with_steering",
    "mark_steering_first_bubble_emitted",
    "mark_steering_side_effect_executed",
    "merge_steering_input",
    "resolve_pre_first_token_steering_enabled",
]
