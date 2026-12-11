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

EMBODIED_PROSE_STATE_INSTRUCTION = (
    "role_state 中的 embodied_prose 是角色自身此刻的身体感受与心绪底色（并非用户处境）；"
    "让它化作说话时的自然语气、松紧与温度，只在这轮话题自然触及时轻带一句，不必原样照念状态。"
)

_SLEEP_EXECUTION_STATES = frozenset({"awake", "sleeping", "interrupted"})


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
    hunger = _leading_clauses(values.get("hunger"), limit=36)
    health = _leading_clauses(values.get("health"), limit=32) if not is_group else ""
    sleep = _leading_clauses(values.get("sleep"), limit=32)
    mood = values.get("mood")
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
        "" if is_group else _leading_clauses(values.get("busy"), limit=30),
        hunger if values.get("hunger_level") != "sated" else "",
        health if values.get("health_level") != "well" else "",
        "" if is_group else _leading_clauses(values.get("cycle"), limit=32),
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
        return dict(projected) if isinstance(projected, Mapping) else {"state": "unknown"}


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
        sleep_exec = simulation.get("sleep_execution")
        if isinstance(sleep_exec, Mapping):
            exec_state = sleep_exec.get("state")
            if isinstance(exec_state, str) and exec_state in _SLEEP_EXECUTION_STATES:
                projected["sleep_execution"] = {"state": exec_state}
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
    "EmbodiedProseStateProjectionPolicy",
    "STATE_PROJECTION_REGISTRY",
    "STATE_PROJECTION_STYLES",
    "STATE_PROJECTION_STYLE_EMBODIED_PROSE",
    "STATE_PROJECTION_STYLE_STRUCTURED",
    "StateProjectionPolicy",
    "StructuredStateProjectionPolicy",
    "render_embodied_prose",
    "resolve_state_projection_policy",
]
