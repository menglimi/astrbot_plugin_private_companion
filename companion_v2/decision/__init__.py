"""Optional Laya decision-model integration.

The plugin ships typed-question adapters only. Laya's Python package is
installed in the AstrBot runtime, and checkpoints are fetched by Laya itself.
"""

from .contract import (
    DECISION_FIELDS,
    LayaDecision,
    DecisionContractError,
    deterministic_skip_reason,
    parse_decision,
)
from .service import LayaDecisionService
from .store import LayaSettingsStore
from .turn_intent_bundle import (
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    has_hard_crisis_signal,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)

__all__ = [
    "DECISION_FIELDS",
    "DecisionContractError",
    "LayaDecision",
    "LayaDecisionService",
    "LayaSettingsStore",
    "TurnIntentBundle",
    "coerce_turn_intent_bundle",
    "compose_turn_intent_questions",
    "deterministic_skip_reason",
    "has_hard_crisis_signal",
    "parse_decision",
    "parse_turn_intent_bundle",
    "render_turn_intent_state",
]
