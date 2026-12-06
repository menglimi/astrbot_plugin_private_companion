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
from .port import (
    LAYA_DECISION_PORT_ATTR,
    LayaDecisionPort,
    get_registered_laya_decision_port,
    register_laya_decision_port,
    unregister_laya_decision_port,
)
from .service import (
    LayaDecisionService,
    flush_laya_ledger,
    flush_laya_ledger_async,
    shutdown_laya_ledger_writer,
    shutdown_laya_ledger_writer_async,
)
from .store import LayaSettingsStore, clear_laya_settings_cache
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
    "LAYA_DECISION_PORT_ATTR",
    "LayaDecision",
    "LayaDecisionPort",
    "LayaDecisionService",
    "LayaSettingsStore",
    "TurnIntentBundle",
    "clear_laya_settings_cache",
    "coerce_turn_intent_bundle",
    "compose_turn_intent_questions",
    "deterministic_skip_reason",
    "flush_laya_ledger",
    "flush_laya_ledger_async",
    "get_registered_laya_decision_port",
    "has_hard_crisis_signal",
    "parse_decision",
    "parse_turn_intent_bundle",
    "register_laya_decision_port",
    "render_turn_intent_state",
    "shutdown_laya_ledger_writer",
    "shutdown_laya_ledger_writer_async",
    "unregister_laya_decision_port",
]
