"""Policy registry for role state prompt projection (structured vs embodied_prose).

Uses ``Protocol + PolicyRegistry`` (``MappingProxyType``) instead of global boolean
branches. ``structured`` preserves byte-identical existing behavior as the upstream
default; ``embodied_prose`` renders a compact first-person somatic/mood feel
(<= 60 visible characters, zero raw numeric leakage).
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
EMBODIED_PROSE_MAX_CHARS = 60

EMBODIED_PROSE_STATE_INSTRUCTION = (
    "role_state 中的 embodied_prose 是角色自身此刻的身体感受与心绪底色（并非用户处境）；"
    "让它化作说话时的自然语气、松紧与温度，只在这轮话题自然触及时轻带一句，不必原样照念状态。"
)

_SLEEP_EXECUTION_STATES = frozenset({"awake", "sleeping", "interrupted"})


def _trim_sentence(text: str, *, max_chars: int) -> str:
    cleaned = " ".join(str(text or "").split()).strip("，,、；; ")
    if not cleaned:
        return ""
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip("，,、；; ") + "…"


def render_embodied_prose(
    simulation: Mapping[str, Any],
    *,
    scope_kind=None,
    max_chars: int = EMBODIED_PROSE_MAX_CHARS,
) -> str:
    """Render a compact <=60-char first-person embodied feel with zero raw numbers."""
    if not isinstance(simulation, Mapping):
        return ""
    is_group = scope_kind is ScopeKind.GROUP
    effective = (
        PrivacyBoundaryEnforcer.strip_private_role_state(dict(simulation), scope_kind=ScopeKind.GROUP)
        if is_group
        else dict(simulation)
    )
    values = effective.get("values") if isinstance(effective.get("values"), Mapping) else {}
    fragments: list[str] = []

    sleep_phrase = humanized._sleep_execution_text(effective)
    if sleep_phrase:
        fragments.append(sleep_phrase)

    energy_text = humanized.energy_phrase(values.get("energy"))
    if energy_text:
        fragments.append(energy_text)

    mood_val = values.get("mood")
    mood_text = ""
    if isinstance(mood_val, str) and mood_val.strip():
        mood_text = " ".join(mood_val.split())
    elif isinstance(mood_val, Mapping):
        desc = mood_val.get("description")
        if isinstance(desc, str) and desc.strip():
            mood_text = " ".join(desc.split())
    if mood_text and mood_text not in fragments:
        fragments.append(mood_text)

    body_keys = ("sleep", "hunger") if is_group else ("sleep", "hunger", "health", "cycle")
    for key in body_keys:
        raw = values.get(key)
        if isinstance(raw, str) and raw.strip():
            text = " ".join(raw.split())
            if text and text not in fragments:
                fragments.append(text)

    if not fragments:
        return ""
    prefix = "此刻我感觉"
    body = "，".join(fragments[:3])
    combined = prefix + body
    if not combined.endswith(("。", "…")):
        combined += "。"
    return _trim_sentence(combined, max_chars=max_chars)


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
    """Compact <=60-char first-person somatic prose with zero raw numeric leakage."""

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
