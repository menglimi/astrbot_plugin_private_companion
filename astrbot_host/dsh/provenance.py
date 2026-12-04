"""Process-local provenance for internal reports, never a payload boolean."""
from __future__ import annotations

from dataclasses import dataclass
from weakref import WeakKeyDictionary


@dataclass(frozen=True)
class InternalCause:
    event_id: str
    owner_umo: str
    dsh_session_id: str


_causes = WeakKeyDictionary()


def register_internal(event, cause):
    if not isinstance(cause, InternalCause) or event.unified_msg_origin != cause.owner_umo:
        raise ValueError("internal report must retain the bound private route")
    _causes[event] = cause


def internal_cause(event):
    try:
        return _causes.get(event)
    except TypeError:
        # Only events that can be registered can carry report provenance.
        return None


def is_internal(event):
    return internal_cause(event) is not None
