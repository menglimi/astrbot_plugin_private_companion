"""Unit tests for zero-over-defense reactions, unlimited explicit pokes, and ambiguous OneBot receipts."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest

from astrbot.core.agent.runners.tool_loop_agent_runner import ToolLoopAgentRunner
from astrbot_host import qq_pre_reply_reaction as reaction
from astrbot_host.core_reply_native_send import _format_ambiguous_delivery_receipt
from companion_v2.conversation.interaction_tools import POKE_SPEC
from companion_v2.conversation.pokes import (
    DEFAULT_POKE_PACING_MAX_MS,
    DEFAULT_POKE_PACING_MIN_MS,
    MAX_BACK_TIMES,
    MAX_TOOL_POKE_TIMES,
    POKE_TOOL_SCHEMA_MAX_TIMES,
    PokePolicy,
    sample_poke_pacing_seconds,
)


def test_hourglass_pre_reply_reaction_routes_to_processing_ack_and_auto_clears():
    settings = reaction.read_settings({"qq_pre_reply_reaction": {
        "enabled": True,
        "picker_mode": "hybrid",
        "semantics_mode": "auto",
        "clear_after_reply": True,
    }})
    # hybrid:hourglass (9203) MUST route to processing_ack so it auto-clears after reply.
    hourglass_policy = reaction.resolve_track_policy(settings, picker_source="hybrid:hourglass")
    assert hourglass_policy == reaction.REACTION_TRACK_REGISTRY["processing_ack"]
    assert hourglass_policy.clear_on_reply is True

    # Intentional emotional reactions stay emotional_keep (not auto-cleared).
    heart_policy = reaction.resolve_track_policy(settings, picker_source="hybrid:affection")
    assert heart_policy == reaction.REACTION_TRACK_REGISTRY["emotional_keep"]
    assert heart_policy.clear_on_reply is False

    # Preserved intentional LLM tool reaction is NEVER cleared even if track is processing_ack.
    preserved_key = reaction._emoji_key(9203, "2")
    entry = {
        "settings": settings,
        "picker_source": "hybrid:hourglass",
        "applied_emoji_id": 9203,
        "applied_emoji_type": "2",
        "removed": False,
        "preserved_emojis": {preserved_key},
    }
    assert reaction._should_clear_reaction(entry, reason="reply_finished") is False
    entry["preserved_emojis"] = set()
    assert reaction._should_clear_reaction(entry, reason="reply_finished") is True


def test_poke_policy_decoupled_from_passive_max_5_and_supports_unlimited_with_burst_backoff():
    assert MAX_BACK_TIMES == 5
    assert POKE_TOOL_SCHEMA_MAX_TIMES >= 30
    assert MAX_TOOL_POKE_TIMES >= 30

    # 0 = unlimited parses cleanly without raising ValueError!
    unlimited = PokePolicy.parse({"enabled": True, "tool_max_times": 0, "tool_rate_limit_per_min": 0})
    assert unlimited.tool_max_times == 0
    assert unlimited.tool_rate_limit_per_min == 0

    high = PokePolicy.parse({"enabled": True, "tool_max_times": 30, "tool_rate_limit_per_min": 180})
    assert high.tool_max_times == 30
    assert high.tool_rate_limit_per_min == 180

    # Passive back_times remains politely bounded to 1..5.
    with pytest.raises(ValueError):
        PokePolicy.parse({"enabled": True, "back_times": 6})

    schema = json.loads(POKE_SPEC.parameters_json)
    assert schema["properties"]["times"]["maximum"] == POKE_TOOL_SCHEMA_MAX_TIMES

    # Steps 1..5 stay in [350ms, 700ms]; step >= 6 (step_index >= 5) applies gentle +80..200ms backoff.
    for _ in range(20):
        normal_gap = sample_poke_pacing_seconds(DEFAULT_POKE_PACING_MIN_MS, DEFAULT_POKE_PACING_MAX_MS, step_index=2)
        assert 0.35 <= normal_gap <= 0.70
        backoff_gap = sample_poke_pacing_seconds(DEFAULT_POKE_PACING_MIN_MS, DEFAULT_POKE_PACING_MAX_MS, step_index=5)
        assert 0.43 <= backoff_gap <= 0.90


def test_ambiguous_onebot_receipt_does_not_trip_tool_circuit_breaker():
    raw = _format_ambiguous_delivery_receipt(RuntimeError("result=241 send timeout"))
    payload = json.loads(raw)
    assert payload["delivery_status"] == "unknown"
    assert payload["retry_allowed"] is False
    assert payload["ok"] is True
    assert payload["status"] == "accepted_unconfirmed"
    assert payload["non_fatal_ambiguous_ack"] is True

    fake_result = NS(structuredContent=None, isError=False)
    is_failure, immediate_trip = ToolLoopAgentRunner._classify_tool_result_failure(fake_result, raw)
    assert is_failure is False
    assert immediate_trip is False
