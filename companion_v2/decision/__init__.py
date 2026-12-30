"""Optional Laya decision-model integration.

The plugin ships typed-question adapters only. Laya's Python package is
installed in the AstrBot runtime, and checkpoints are fetched by Laya itself.
"""

from .client import (
    ALL_LAYA_LANES,
    GEMINI_DECISION_MIN_TIMEOUT_SECONDS,
    LANE_BACKGROUND_COMPANION,
    LANE_BACKGROUND_MEMORY,
    LANE_REALTIME_CHAT,
    REMOTE_DECISION_MIN_TIMEOUT_SECONDS,
    coerce_positive_timeout,
    expand_outer_timeout,
    infer_laya_lane,
    normalize_laya_lane,
    remote_decision_timeout_floor,
    resolve_effective_timeout,
)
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
from .store import (
    DECISION_TIER_COMPACT_4B,
    DECISION_TIER_GEMINI,
    DECISION_TIER_OFFICIAL_JEV,
    LayaSettingsStore,
    clear_laya_settings_cache,
    resolve_decision_capability_tier,
    resolve_decision_context_limits,
    resolve_decision_wait_budget,
    resolve_effective_timeout_mode,
)
from .turn_intent_bundle import (
    TurnIntentBundle,
    coerce_turn_intent_bundle,
    compose_turn_intent_questions,
    has_hard_crisis_signal,
    parse_turn_intent_bundle,
    render_turn_intent_state,
)

__all__ = [
    "ALL_LAYA_LANES",
    "DECISION_FIELDS",
    "DECISION_TIER_COMPACT_4B",
    "DECISION_TIER_GEMINI",
    "DECISION_TIER_OFFICIAL_JEV",
    "DecisionContractError",
    "GEMINI_DECISION_MIN_TIMEOUT_SECONDS",
    "LANE_BACKGROUND_COMPANION",
    "LANE_BACKGROUND_MEMORY",
    "LANE_REALTIME_CHAT",
    "LAYA_DECISION_PORT_ATTR",
    "LayaDecision",
    "LayaDecisionPort",
    "LayaDecisionService",
    "LayaSettingsStore",
    "REMOTE_DECISION_MIN_TIMEOUT_SECONDS",
    "TurnIntentBundle",
    "clear_laya_settings_cache",
    "coerce_positive_timeout",
    "coerce_turn_intent_bundle",
    "compose_turn_intent_questions",
    "deterministic_skip_reason",
    "expand_outer_timeout",
    "flush_laya_ledger",
    "flush_laya_ledger_async",
    "get_registered_laya_decision_port",
    "has_hard_crisis_signal",
    "infer_laya_lane",
    "normalize_laya_lane",
    "parse_decision",
    "parse_turn_intent_bundle",
    "register_laya_decision_port",
    "remote_decision_timeout_floor",
    "render_turn_intent_state",
    "resolve_decision_capability_tier",
    "resolve_decision_context_limits",
    "resolve_decision_wait_budget",
    "resolve_effective_timeout",
    "resolve_effective_timeout_mode",
    "shutdown_laya_ledger_writer",
    "shutdown_laya_ledger_writer_async",
    "unregister_laya_decision_port",
]
