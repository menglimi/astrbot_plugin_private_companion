"""Policy registry for role state prompt projection (structured vs embodied_prose).

Uses ``Protocol + PolicyRegistry`` (``MappingProxyType``) instead of global boolean
branches. ``structured`` preserves byte-identical existing behavior as the upstream
default; ``embodied_prose`` renders a compact first-person somatic/mood feel
(up to 110 visible characters, with energy expressed in words).
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Protocol

from companion_v2.foundation.refs import ScopeKind
from companion_v2.role_work.state import humanized
from companion_v2.sources.privacy import PrivacyBoundaryEnforcer


STATE_PROJECTION_STYLE_STRUCTURED = "structured"
STATE_PROJECTION_STYLE_EMBODIED_PROSE = "embodied_prose"
DEFAULT_STATE_PROJECTION_STYLE = STATE_PROJECTION_STYLE_STRUCTURED
STATE_PROJECTION_STYLES = frozenset({
    STATE_PROJECTION_STYLE_STRUCTURED,
    STATE_PROJECTION_STYLE_EMBODIED_PROSE,
})
EMBODIED_PROSE_MAX_CHARS = 110

ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION = (
    "若同一持续状态（如刚醒犯困、有点饿、正忙等）在最近几轮对话里已经带过，"
    "后续连续回复切勿反复用相似句式开头或结尾复读，优先紧扣当下聊天内容自然接话。"
)

EMBODIED_PROSE_STATE_INSTRUCTION = (
    "role_state 中的 embodied_prose 是角色自身此刻的身体感受与心绪底色（并非用户处境）；"
    "让它化作说话时的自然语气、松紧与温度，只在这轮话题自然触及时轻带一句，不必原样照念状态。"
    + ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION
)

_SLEEP_EXECUTION_STATES = frozenset({"awake", "sleeping", "interrupted"})

# Foreground chat-safe subsets of solver-maintained state blocks.
# Background maintenance (`role_work/state/maintenance.py`) always reads full
# raw records and never runs through this foreground projection.
_FOREGROUND_CYCLE_KEYS = frozenset({
    "applicability",
    "phase",
    "phase_expression",
    "expression_prompt",
})
_FOREGROUND_AWAKE_SLEEP_KEYS = frozenset({
    "state",
    "awake_minutes",
    "sleep_pressure",
})
_FOREGROUND_ACTIVE_SLEEP_KEYS = frozenset({
    "state",
    "timezone",
    "planned_wake_at",
    "slept_minutes",
    "minutes_until_wake",
    "awake_minutes",
    "early_interruptions",
    "sleep_progress_note",
    "pre_bedtime_state_stale",
})
_FOREGROUND_SLEEPING_ONLY_KEYS = _FOREGROUND_ACTIVE_SLEEP_KEYS - frozenset({"awake_minutes"})


def slim_foreground_simulation(simulation: Mapping[str, Any]) -> dict[str, Any]:
    """Strip solver-internal metadata from ``role_state.simulation`` for foreground chat.

    Removes verbose 22-field ``cycle_timeline`` solver internals, non-sleeping
    18-field ``sleep_execution`` receipts, internal ``mood_dynamics`` decay
    tables (already distilled into qualitative tone instructions), and null/empty
    placeholder ``values`` while keeping every conversational feeling intact.
    """
    if not isinstance(simulation, Mapping):
        return {"state": "unknown"}
    out = dict(simulation)

    # 1. mood_dynamics is solver/decay telemetry already rendered into prose by
    #    ConversationStateContext.instruction(); never dump raw decay tables to chat.
    out.pop("mood_dynamics", None)

    # 2. Slim cycle_timeline from ~22 solver fields down to 2-4 foreground cues.
    raw_cycle = out.get("cycle_timeline")
    if isinstance(raw_cycle, Mapping):
        if raw_cycle.get("applicability") != "applicable":
            out.pop("cycle_timeline", None)
        else:
            slim_cycle = {
                k: v for k, v in raw_cycle.items()
                if k in _FOREGROUND_CYCLE_KEYS and v not in (None, "")
            }
            if slim_cycle:
                out["cycle_timeline"] = slim_cycle
            else:
                out.pop("cycle_timeline", None)

    # 3. Slim sleep_execution: awake state needs no 18-field sleep receipt;
    #    sleeping/interrupted states keep only active wake/progress facts.
    raw_sleep = out.get("sleep_execution")
    if isinstance(raw_sleep, Mapping):
        sleep_state = raw_sleep.get("state")
        if sleep_state == "awake":
            slim_sleep: dict[str, Any] = {
                k: v for k, v in raw_sleep.items()
                if k in _FOREGROUND_AWAKE_SLEEP_KEYS and v is not None
            }
            awake_mins = raw_sleep.get("awake_minutes")
            if (
                raw_sleep.get("ended_at")
                and type(awake_mins) is int
                and 0 <= awake_mins <= 25
            ):
                slim_sleep["ended_at"] = raw_sleep["ended_at"]
            out["sleep_execution"] = slim_sleep or {"state": "awake"}
        elif sleep_state in ("sleeping", "interrupted"):
            allowed_keys = (
                _FOREGROUND_ACTIVE_SLEEP_KEYS
                if sleep_state == "interrupted"
                else _FOREGROUND_SLEEPING_ONLY_KEYS
            )
            slim_sleep = {
                k: v for k, v in raw_sleep.items()
                if k in allowed_keys and v is not None
            }
            out["sleep_execution"] = slim_sleep or {"state": sleep_state}

    # 4. Drop pure null / empty-list placeholders inside values without dropping real feelings.
    raw_values = out.get("values")
    if isinstance(raw_values, Mapping):
        cleaned_values = {
            k: v for k, v in raw_values.items()
            if v is not None and v != "" and v != []
        }
        out["values"] = cleaned_values

    return out


_CLAUSE_MARKS = "，、；。！？,.!?"


def _leading_clauses(raw: object, *, limit: int) -> str:
    if not isinstance(raw, str):
        return ""
    text = " ".join(raw.split()).strip(_CLAUSE_MARKS + " ")
    if len(text) <= limit:
        return text
    for index in range(limit, 0, -1):
        if text[index] in _CLAUSE_MARKS:
            return text[:index].rstrip(_CLAUSE_MARKS + " ")
    return text


def render_embodied_prose(
    simulation: Mapping[str, Any],
    *,
    scope_kind=None,
    max_chars: int = EMBODIED_PROSE_MAX_CHARS,
) -> str:
    """Express the role's most relevant feelings as bounded first-person prose."""
    if not isinstance(simulation, Mapping):
        return ""
    is_group = scope_kind is ScopeKind.GROUP
    effective = (
        PrivacyBoundaryEnforcer.strip_private_role_state(dict(simulation), scope_kind=scope_kind)
        if is_group else simulation
    )
    values = effective.get("values")
    if not isinstance(values, Mapping):
        values = {}
    sleep_exec = effective.get("sleep_execution")
    stale_pre_bedtime = isinstance(sleep_exec, Mapping) and bool(sleep_exec.get("pre_bedtime_state_stale"))
    hunger = _leading_clauses(values.get("hunger"), limit=36)
    health = _leading_clauses(values.get("health"), limit=32) if not is_group else ""
    sleep = "" if stale_pre_bedtime else _leading_clauses(values.get("sleep"), limit=32)
    mood = None if stale_pre_bedtime else values.get("mood")
    if isinstance(mood, Mapping):
        mood = mood.get("description")
    location = "" if is_group else _leading_clauses(values.get("location"), limit=24)
    if location and not location.startswith(("在", "正待在", "眼下在")):
        location = f"眼下在{location}"

    conditions = humanized._condition_texts(dict(effective), 1) if not is_group else []
    fragments = (
        _leading_clauses(humanized._sleep_execution_text(effective), limit=36),
        humanized.energy_phrase(values.get("energy")),
        hunger if values.get("hunger_level") in ("hungry", "full") else "",
        health if values.get("health_level") in ("strained", "recovering") else "",
        _leading_clauses(conditions[0], limit=32) if conditions else "",
        sleep if values.get("sleep_level") in ("sleepy", "restless", "rest") else "",
        location,
        _leading_clauses(mood, limit=44),
        "" if (is_group or stale_pre_bedtime) else _leading_clauses(values.get("busy"), limit=30),
        hunger if values.get("hunger_level") != "sated" else "",
        health if values.get("health_level") != "well" else "",
        "" if (is_group or stale_pre_bedtime) else _leading_clauses(values.get("cycle"), limit=32),
        sleep if values.get("sleep_level") != "awake" else "",
    )
    if not any(fragments):
        fragments = (hunger, health, sleep)

    prefix = "此刻我感觉"
    remaining = max_chars - len(prefix) - 1
    chosen = []
    for fragment in fragments:
        if remaining <= 0 or len(chosen) == 5:
            break
        clauses = _leading_clauses(fragment, limit=remaining)
        if clauses and len(clauses) <= remaining and clauses not in chosen:
            chosen.append(clauses)
            remaining -= len(clauses) + 1
    return prefix + "，".join(chosen) + "。" if chosen else ""


class StateProjectionPolicy(Protocol):
    name: str

    def project(
        self,
        simulation: Mapping[str, Any],
        *,
        scope_kind=None,
        cycle_hint_mode: str = "default",
        feeling_only: bool = False,
        feeling_projector=None,
        cycle_off_projector=None,
    ) -> dict[str, Any]:
        ...


class StructuredStateProjectionPolicy:
    """Default structured projection preserving byte-identical upstream semantics."""

    name = STATE_PROJECTION_STYLE_STRUCTURED

    def project(
        self,
        simulation: Mapping[str, Any],
        *,
        scope_kind=None,
        cycle_hint_mode: str = "default",
        feeling_only: bool = False,
        feeling_projector=None,
        cycle_off_projector=None,
        slim_solver_fields: bool = False,
    ) -> dict[str, Any]:
        if feeling_only and callable(feeling_projector):
            return feeling_projector(simulation, scope_kind=scope_kind)
        projected = (
            cycle_off_projector(simulation)
            if cycle_hint_mode == "off" and callable(cycle_off_projector)
            else simulation
        )
        if scope_kind is ScopeKind.GROUP:
            projected = PrivacyBoundaryEnforcer.strip_private_role_state(
                projected, scope_kind=ScopeKind.GROUP,
            )
        result = dict(projected) if isinstance(projected, Mapping) else {"state": "unknown"}
        if slim_solver_fields:
            return slim_foreground_simulation(result)
        return result


class EmbodiedProseStateProjectionPolicy:
    """Compact first-person prose that prioritizes the role's salient feelings."""

    name = STATE_PROJECTION_STYLE_EMBODIED_PROSE

    def project(
        self,
        simulation: Mapping[str, Any],
        *,
        scope_kind=None,
        cycle_hint_mode: str = "default",
        feeling_only: bool = False,
        feeling_projector=None,
        cycle_off_projector=None,
    ) -> dict[str, Any]:
        del cycle_hint_mode, feeling_only, feeling_projector, cycle_off_projector
        if not isinstance(simulation, Mapping):
            return {"state": "unknown", "projection_style": self.name, "embodied_prose": ""}
        prose = render_embodied_prose(simulation, scope_kind=scope_kind)
        projected: dict[str, Any] = {
            "state": simulation.get("state", "saved"),
            "projection_style": self.name,
            "embodied_prose": prose,
        }
        raw_revision = simulation.get("revision")
        if type(raw_revision) is int and raw_revision >= 0:
            projected["revision"] = raw_revision
        sleep_exec = simulation.get("sleep_execution")
        if isinstance(sleep_exec, Mapping):
            exec_state = sleep_exec.get("state")
            if isinstance(exec_state, str) and exec_state in _SLEEP_EXECUTION_STATES:
                if exec_state in ("sleeping", "interrupted"):
                    allowed_keys = (
                        _FOREGROUND_ACTIVE_SLEEP_KEYS
                        if exec_state == "interrupted"
                        else _FOREGROUND_SLEEPING_ONLY_KEYS
                    )
                    slim_sleep = {
                        k: v for k, v in sleep_exec.items()
                        if k in allowed_keys and v is not None
                    }
                    projected["sleep_execution"] = slim_sleep or {"state": exec_state}
                else:
                    slim_awake: dict[str, Any] = {"state": exec_state}
                    if sleep_exec.get("pre_bedtime_state_stale"):
                        slim_awake["pre_bedtime_state_stale"] = True
                        if sleep_exec.get("sleep_progress_note"):
                            slim_awake["sleep_progress_note"] = sleep_exec["sleep_progress_note"]
                    projected["sleep_execution"] = slim_awake
        return projected


STATE_PROJECTION_REGISTRY: Mapping[str, StateProjectionPolicy] = MappingProxyType({
    STATE_PROJECTION_STYLE_STRUCTURED: StructuredStateProjectionPolicy(),
    STATE_PROJECTION_STYLE_EMBODIED_PROSE: EmbodiedProseStateProjectionPolicy(),
})


def resolve_state_projection_policy(style: str | None) -> StateProjectionPolicy:
    if isinstance(style, str) and style in STATE_PROJECTION_REGISTRY:
        return STATE_PROJECTION_REGISTRY[style]
    return STATE_PROJECTION_REGISTRY[DEFAULT_STATE_PROJECTION_STYLE]


__all__ = [
    "DEFAULT_STATE_PROJECTION_STYLE",
    "EMBODIED_PROSE_MAX_CHARS",
    "EMBODIED_PROSE_STATE_INSTRUCTION",
    "ROLE_STATE_CROSS_TURN_ANTI_REPETITION_INSTRUCTION",
    "EmbodiedProseStateProjectionPolicy",
    "STATE_PROJECTION_REGISTRY",
    "STATE_PROJECTION_STYLES",
    "STATE_PROJECTION_STYLE_EMBODIED_PROSE",
    "STATE_PROJECTION_STYLE_STRUCTURED",
    "StateProjectionPolicy",
    "StructuredStateProjectionPolicy",
    "render_embodied_prose",
    "resolve_state_projection_policy",
    "slim_foreground_simulation",
]
