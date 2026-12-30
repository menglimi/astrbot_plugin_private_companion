"""Unit tests for clean-room group naturalness upgrades (smart_pushed, stay_silent, still_fits, peer framing, opener diversity, group steering protection)."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace as NS

import pytest

from astrbot.core.message.components import Plain, Reply
from astrbot.core.message.message_event_result import MessageChain
from astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
from astrbot_host.core_reply_perception import _format_group_addressee_framing
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
    evaluate_post_gen_freshness_gate,
)
from astrbot_host.core_reply_tools import (
    GROUP_STAY_SILENT_ACTION,
    GROUP_STAY_SILENT_SPEC,
    LEAN_GROUP_TOOL_ORDER,
)
from companion_v2.conversation.outbound_plan import (
    DEFAULT_REPLY_QUOTE_POLICY,
    REPLY_QUOTE_POLICIES,
    SmartPushedReplyQuotePolicy,
    resolve_reply_quote_policy,
)
from companion_v2.conversation.passive_cadence import (
    DEFAULTS as PASSIVE_CADENCE_DEFAULTS,
    PassiveCadenceSettings,
    compose_cadence_cue,
    detect_passive_cadence_streaks,
    extract_structural_opener_prefix,
)
from companion_v2.conversation.reply_settings import (
    GROUP_AUTO_QUOTE_POLICIES,
    GROUP_RHYTHM_DEFAULTS,
    group_rhythm_settings,
    outbound_settings,
)
from companion_v2.decision.prompt import (
    build_state,
    decision_questions,
    render_model_state,
)


def test_board_94_zero_surprise_defaults_all_new_behavioral_switches_off():
    # Legacy defaults remain unchanged except calibrated group_auto_quote_policy="smart_pushed".
    assert DEFAULT_REPLY_QUOTE_POLICY == "classic"
    assert GROUP_RHYTHM_DEFAULTS["group_auto_quote_policy"] == "smart_pushed"
    assert GROUP_RHYTHM_DEFAULTS["group_zone_c_temporal_elision_enabled"] is False
    assert GROUP_RHYTHM_DEFAULTS["group_laya_peer_framing_enabled"] is False
    assert GROUP_RHYTHM_DEFAULTS["group_voluntary_silence_enabled"] is False
    assert GROUP_RHYTHM_DEFAULTS["group_post_gen_freshness_gate_enabled"] is False
    assert PASSIVE_CADENCE_DEFAULTS["passive_cadence_opener_diversity_enabled"] is False

    # Opt-in values validate cleanly.
    assert "smart_pushed" in REPLY_QUOTE_POLICIES
    assert "smart_pushed" in GROUP_AUTO_QUOTE_POLICIES
    rhythm = group_rhythm_settings({
        "group_auto_quote_policy": "smart_pushed",
        "group_zone_c_temporal_elision_enabled": True,
        "group_laya_peer_framing_enabled": True,
        "group_voluntary_silence_enabled": True,
        "group_post_gen_freshness_gate_enabled": True,
    })
    assert rhythm["group_auto_quote_policy"] == "smart_pushed"
    assert rhythm["group_voluntary_silence_enabled"] is True
    out = outbound_settings({"reply_quote_policy": "smart_pushed"})
    assert out["reply_quote_policy"] == "smart_pushed"
    cad = PassiveCadenceSettings.from_values({"passive_cadence_opener_diversity_enabled": True})
    assert cad.opener_diversity_enabled is True


def test_smart_pushed_quote_policy_replaces_12s_latency_heuristic():
    policy = resolve_reply_quote_policy("smart_pushed")
    assert isinstance(policy, SmartPushedReplyQuotePolicy)

    # Adjacent turn (pushed=0) after 25s deep-thinking: NO redundant quote!
    assert policy.resolve({}, text="嗯，刚听完这首。", target_id="9001", target_distance=0, response_latency_seconds=25.0) == ""
    # Someone pushed 1+ message in between -> deterministic quote!
    assert policy.resolve({}, text="嗯，刚听完这首。", target_id="9001", target_distance=1, response_latency_seconds=4.0) == "9001"
    # Extreme >=60s delay fallback -> deterministic quote!
    assert policy.resolve({}, text="抱歉刚忙完。", target_id="9001", target_distance=0, response_latency_seconds=62.0) == "9001"
    # Merged multi-target route -> deterministic quote!
    assert policy.resolve({"_is_multitarget_route": True}, text="你那边先这样。", target_id="9001", target_distance=0, response_latency_seconds=2.0) == "9001"

    # End-to-end outbound helper respects silent_suppressed & smart_pushed!
    extras: dict = {"_companion_v2_core_reply_context": {}}
    event = NS(get_extra=lambda k, d=None: extras.get(k, d))
    prepared = {
        "channel": "group",
        "outbound_settings": {
            "reply_quote_enabled": False,
            "reply_quote_group_enabled": True,
            "group_auto_quote_policy": "smart_pushed",
            "component_order": "[]",
        },
        "native_inputs": [("9001", "202")],
    }
    msg = MessageChain(chain=[Plain("没插队就别引用")])
    # With silent_suppressed=True -> empty chain (0 bubbles leaked!).
    extras["_companion_v2_core_reply_context"]["silent_suppressed"] = True
    suppressed = prepare_core_reply_outbound_message(event, prepared, msg)
    assert getattr(suppressed, "chain", None) == []


def test_structural_opener_diversity_catches_prefix_and_two_bubble_loops_without_wordlists():
    assert extract_structural_opener_prefix("哼，这有什么好急的。") == "哼"
    assert extract_structural_opener_prefix("不过话说回来，确实不错。") == "不过"

    turns = [
        "哼，你倒是挺会挑时候。",
        "随便你，反正我没意见。",
        "哼，这次就算你蒙对了。",
    ]
    # Default OFF -> zero trigger!
    off_sig = detect_passive_cadence_streaks(turns, opener_diversity_enabled=False)
    assert off_sig.repeated_opener_prefix_triggered is False

    # Opt-in ON -> catches repeated structural opener prefix "哼" cleanly!
    on_sig = detect_passive_cadence_streaks(turns, opener_diversity_enabled=True)
    assert on_sig.repeated_opener_prefix_triggered is True
    assert on_sig.repeated_opener_prefix_token == "哼"
    assert on_sig.repeated_opener_prefix_hits == 2
    cue = compose_cadence_cue(on_sig)
    assert cue is not None and "哼" in cue

    # 2-bubble discourse skeleton repeat ("不过… / 反正…") caught structurally too!
    two_bubble_turns = [
        "不过这次还算稳。\n反正别太晚睡就行。",
        "今天风挺大。",
        "不过节奏稍微偏快了。\n反正明天再顺一遍。",
    ]
    sk_sig = detect_passive_cadence_streaks(two_bubble_turns, opener_diversity_enabled=True)
    assert sk_sig.repeated_opener_prefix_triggered is True
    assert sk_sig.repeated_opener_prefix_token == "不过"

    # Varied natural openers stay 100% clean (returns None cue).
    varied = ["今天练完琴有点饿。", "那家店关得早。", "明早出门记得带伞。"]
    clean_sig = detect_passive_cadence_streaks(varied, opener_diversity_enabled=True)
    assert clean_sig.repeated_opener_prefix_triggered is False
    assert compose_cadence_cue(clean_sig) is None


def test_group_addressee_temp_framing_and_peer_participant_laya_framing():
    # Per-turn temp addressee framing: TRIGGER_AT vs TRIGGER_ACTIVE.
    at_line = _format_group_addressee_framing({
        "channel": "group",
        "speaker_display_name": "小白金",
        "group_admission": {"mentioned": True, "reason": "mention"},
        "group_trigger": {"mentioned": True, "mentions_others": False},
    })
    assert "TRIGGER_AT" in at_line and "小白金 -> 你" in at_line

    active_group = _format_group_addressee_framing({
        "channel": "group",
        "speaker_display_name": "阿明",
        "group_admission": {"mentioned": False, "reason": "interject"},
        "group_trigger": {"mentioned": False, "mentions_others": False},
    })
    assert "TRIGGER_ACTIVE" in active_group and "阿明 -> 群" in active_group

    # Peer-participant group Laya framing (opt-in via peer_framing_enabled=True).
    facts_legacy = {
        "scope_kind": "group",
        "user_text": "今晚谁打游戏",
        "group_participation_policy": {"peer_framing_enabled": False},
    }
    q_legacy = decision_questions(facts_legacy, {"action": True})
    assert "普通成员而非客服助手" not in q_legacy["action"]["instructions"]

    facts_peer = {
        "scope_kind": "group",
        "user_text": "今晚谁打游戏",
        "persona_summary": "冬马和纱，外冷内热的钢琴家，平时话少但熟人面前偶尔吐槽。",
        "talking_to": "阿明 -> 群",
        "group_participation_policy": {"peer_framing_enabled": True},
    }
    q_peer = decision_questions(facts_peer, {"action": True})
    assert "普通成员而非客服助手" in q_peer["action"]["instructions"]
    rendered = json.loads(render_model_state(build_state(facts_peer, {"action": True})))
    rendered_facts = rendered.get("facts", rendered)
    assert rendered_facts["talking_to"] == "阿明 -> 群"
    assert "冬马和纱" in rendered_facts["persona_summary"]

    # group_stay_silent tool spec is cleanly registered for lean/standard/full opt-in!
    assert GROUP_STAY_SILENT_ACTION in LEAN_GROUP_TOOL_ORDER
    assert GROUP_STAY_SILENT_SPEC.action == "group.stay_silent"


def test_post_gen_still_fits_freshness_gate_and_group_deep_thinking_steering():
    async def _run():
        state: dict = {}

        async def eval_stale(state_json: str, questions: dict):
            payload = json.loads(state_json)
            assert "still_fits" in questions
            assert len(payload["facts"]["new_group_messages"]) == 2
            return {"answers": {"still_fits": {"choice": "stale"}}}

        # Opt-in disabled by default -> bypass!
        off = await evaluate_post_gen_freshness_gate(
            draft_reply="我觉得是方案A",
            new_group_messages=["甲: 已经解决了", "乙: 对，换话题吧"],
            generation_elapsed_seconds=22.0,
            enabled=False,
            laya_evaluator=eval_stale,
            state=state,
        )
        assert off.keep is True and off.checked is False
        assert not state.get("silent_suppressed")

        # Enabled + >=2 new msgs + >15s + Laya returns stale -> suppresses cleanly!
        stale = await evaluate_post_gen_freshness_gate(
            draft_reply="我觉得是方案A",
            new_group_messages=["甲: 已经解决了", "乙: 对，换话题吧"],
            generation_elapsed_seconds=22.0,
            enabled=True,
            laya_evaluator=eval_stale,
            state=state,
        )
        assert stale.keep is False and stale.checked is True
        assert state["silent_suppressed"] is True
        assert state["post_gen_freshness_discarded"] is True

        # Fail-open when Laya raises timeout/error!
        async def eval_boom(*_args):
            raise TimeoutError("laya timeout")

        fail_open = await evaluate_post_gen_freshness_gate(
            draft_reply="我觉得是方案A",
            new_group_messages=["甲: 1", "乙: 2"],
            generation_elapsed_seconds=20.0,
            enabled=True,
            laya_evaluator=eval_boom,
        )
        assert fail_open.keep is True and fail_open.reason == "evaluator_error_fail_open"

    asyncio.run(_run())

    # Group deep-thinking protection: once >=2.0s elapsed, casual same-speaker chatter
    # defers instead of cancelling Gemini HIGH thinking, while recall / explicit @bot still cancels!
    now = [100.0]
    coord = PreFirstTokenSteeringCoordinator(clock=lambda: now[0])
    coord.begin_turn(
        "scope:group:99",
        turn_id="turn-high-think",
        channel="group",
        speaker_id="u-alice",
        initial_text="帮我看下这段乐谱",
        event_id="e-1",
    )
    now[0] = 104.5  # 4.5s into Gemini HIGH thinking!
    casual = coord.try_interrupt(
        "scope:group:99",
        sender_id="u-alice",
        text="哈哈哈顺便问句晚饭吃啥",
        event_id="e-2",
    )
    assert casual.interrupted is False
    assert casual.block_reason is SteeringBlockReason.GROUP_THINKING_IN_FLIGHT
    assert casual.defer_to_next_turn is True

    # Recall or explicit strong interrupt DOES cancel even during deep thinking!
    recall_decision = coord.try_interrupt(
        "scope:group:99",
        sender_id="u-alice",
        text="发错了，看这份新的",
        event_id="e-3",
        is_recall=True,
    )
    assert recall_decision.interrupted is True
    assert recall_decision.block_reason is SteeringBlockReason.NONE
