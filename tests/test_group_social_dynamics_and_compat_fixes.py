"""Comprehensive regression tests for clean-room group & conversation social dynamics:
- Boundary PolicyRegistry dispatch, conservative upstream defaults, zero hardcoded wordlists
- 4 community boundary fixes (#1243, #1283, #1276, #1275)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import errno
import json
import logging
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock

from tests.test_main_no_reply import ENTRY
from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_outbound import prepare_core_reply_outbound_message
from astrbot_host.core_reply_turn_gate import (
    _NO_DISPATCH_OBSERVER_WARNED_SESSIONS,
    install_core_reply_turn,
)
from astrbot_host.group_debounce import GroupDebounce
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.group_debounce_settings import (
    GROUP_DEBOUNCE_TIMING_REGISTRY,
    GroupDebounceSettings,
    GroupDebounceTurnContext,
    infer_preset as infer_group_preset,
    resolve_group_debounce_timing_policy,
)
from companion_v2.conversation.group_high_intensity import (
    DEFAULT_GROUP_AIR_GUARD_MODE,
    GROUP_AIR_GUARD_REGISTRY,
    GroupAirGuardInput,
    evaluate_group_air_guard,
)
from companion_v2.conversation.humanized_expression import (
    ATTENTION_DRIFT_POLICY_REGISTRY,
    DEFAULT_ATTENTION_DRIFT_LEVEL,
    DEFAULT_REPLY_LENGTH_PREFERENCE,
    REPLY_LENGTH_POLICY_REGISTRY,
    attention_drift_instruction,
    reply_length_instruction,
)
from companion_v2.conversation.native_observations import _media_only_observation_text
from companion_v2.conversation.outbound_plan import (
    DEFAULT_REPLY_QUOTE_POLICY,
    REPLY_QUOTE_POLICY_REGISTRY,
    outbound_plan,
    quote_target,
)
from companion_v2.conversation.passive_cadence import detect_passive_cadence_streaks
from companion_v2.conversation.private_debounce import Policy as PrivateDebouncePolicy
from companion_v2.conversation.private_debounce import quiet_seconds
from companion_v2.conversation import reply_settings
from companion_v2.conversation.segmentation import SegmentationPolicy
from companion_v2.conversation.text_processing import (
    BRACKET_CLEANUP_REGISTRY,
    ReplyTextPolicy,
    strip_structural_action_brackets,
    text_policy,
)
from companion_v2.expression import learning
from companion_v2.storage import backup as backup_mod


NOW = datetime(2026, 12, 9, 12, 0, 0, tzinfo=timezone.utc)


class TestSmartNaturalDebounce(unittest.TestCase):
    def test_smart_natural_preset_and_defaults_stay_conservative(self):
        self.assertEqual(GroupDebounceSettings().preset, "standard")
        smart = GroupDebounceSettings.from_preset("smart_natural")
        self.assertEqual(smart.preset, "smart_natural")
        self.assertEqual(smart.min_ms, 2000)
        self.assertEqual(smart.max_ms, 4500)
        self.assertEqual(smart.total_ms, 10000)
        self.assertEqual(
            infer_group_preset(
                enabled=smart.enabled,
                min_ms=smart.min_ms,
                max_ms=smart.max_ms,
                total_ms=smart.total_ms,
                burst_enabled=smart.burst_enabled,
                burst_merge_scope=smart.burst_merge_scope,
                burst_window_seconds=smart.burst_window_seconds,
                burst_rate_threshold=smart.burst_rate_threshold,
                burst_merge_seconds=smart.burst_merge_seconds,
                burst_max_messages=smart.burst_max_messages,
            ),
            "smart_natural",
        )
        self.assertIn("smart_natural", GROUP_DEBOUNCE_TIMING_REGISTRY)

    def test_smart_natural_situational_timings_and_caps(self):
        smart = GroupDebounceSettings.from_preset("smart_natural")
        policy = resolve_group_debounce_timing_policy("smart_natural")

        quiet_open = policy.plan_wait(smart, GroupDebounceTurnContext(is_active_group=False))
        self.assertAlmostEqual(quiet_open.wait_seconds, 2.0)

        active_open = policy.plan_wait(smart, GroupDebounceTurnContext(is_active_group=True))
        self.assertAlmostEqual(active_open.wait_seconds, 4.5)

        same_speaker = policy.plan_wait(
            smart, GroupDebounceTurnContext(is_followup=True, is_same_speaker_followup=True, elapsed_seconds=1.0),
        )
        self.assertAlmostEqual(same_speaker.wait_seconds, 2.0)
        self.assertTrue(same_speaker.extend_batch)

        speaker_switch = policy.plan_wait(
            smart, GroupDebounceTurnContext(is_followup=True, is_speaker_change_followup=True, elapsed_seconds=1.0),
        )
        self.assertAlmostEqual(speaker_switch.wait_seconds, 0.8)

        bare_img = policy.plan_wait(smart, GroupDebounceTurnContext(is_bare_image_without_text=True))
        self.assertGreaterEqual(bare_img.wait_seconds, 4.0)

        sticker_fu = policy.plan_wait(
            smart,
            GroupDebounceTurnContext(is_followup=True, is_pure_sticker=True, current_remaining_seconds=1.2),
        )
        self.assertFalse(sticker_fu.extend_batch)
        self.assertAlmostEqual(sticker_fu.wait_seconds, 1.2)

        capped = policy.plan_wait(
            smart,
            GroupDebounceTurnContext(is_followup=True, is_same_speaker_followup=True, elapsed_seconds=9.3),
        )
        self.assertAlmostEqual(capped.wait_seconds, 0.7)
        self.assertLessEqual(capped.cap_seconds, 10.0)

        mention = GroupDebounce.plan_situational_wait(smart, is_mentioned=True, is_active_group=True)
        self.assertLessEqual(mention.wait_seconds, 1.8)
        self.assertAlmostEqual(mention.wait_seconds, 1.8)

    def test_private_debounce_bare_image_wait_for_balanced_and_patient(self):
        balanced = PrivateDebouncePolicy.from_milliseconds(True, 1200, 3000, 10000, semantic_mode="off", preset="balanced")
        patient = PrivateDebouncePolicy.from_milliseconds(True, 1800, 3800, 12000, semantic_mode="laya", preset="patient")
        fast = PrivateDebouncePolicy.from_milliseconds(True, 900, 2200, 6000, semantic_mode="off", preset="fast")

        self.assertGreaterEqual(quiet_seconds("", balanced, has_attachment=True), 4.0)
        self.assertGreaterEqual(quiet_seconds("", patient, has_attachment=True), 4.0)
        self.assertLess(quiet_seconds("", fast, has_attachment=True), 4.0)


class TestHardDebtAirGuard(unittest.TestCase):
    def test_defaults_and_registry(self):
        self.assertEqual(DEFAULT_GROUP_AIR_GUARD_MODE, "prompt_hint")
        self.assertIn("prompt_hint", GROUP_AIR_GUARD_REGISTRY)
        self.assertIn("hard_debt", GROUP_AIR_GUARD_REGISTRY)

    def test_prompt_hint_mode_keeps_classic_behavior(self):
        res = evaluate_group_air_guard(
            "prompt_hint",
            GroupAirGuardInput(
                reason="question",
                addressed=False,
                at=NOW,
                closeout={"active": False},
                bot_rounds=(NOW - timedelta(seconds=10), NOW - timedelta(seconds=5)),
                recent_member_timestamps=(NOW - timedelta(seconds=3),),
            ),
        )
        self.assertTrue(res.allowed)
        self.assertEqual(res.reason, "prompt_hint_allow")

    def test_hard_debt_bypasses_mentions_and_enforces_turn_debt_with_speech_ledger(self):
        # Direct mention always bypasses
        addressed = evaluate_group_air_guard(
            "hard_debt",
            GroupAirGuardInput(
                reason="mention",
                addressed=True,
                at=NOW,
                closeout={"active": True},
                bot_rounds=(NOW - timedelta(seconds=5),),
                ledger_record={"weight": 0.2, "used_today": 10, "last_act_at": (NOW - timedelta(seconds=5)).isoformat()},
            ),
        )
        self.assertTrue(addressed.allowed)
        self.assertEqual(addressed.reason, "addressed_bypass")

        # Autonomous interjection immediately after bot spoke -> turn debt rejects (0 LLM cost)
        bot_at = NOW - timedelta(seconds=15)
        blocked = evaluate_group_air_guard(
            "hard_debt",
            GroupAirGuardInput(
                reason="question",
                addressed=False,
                at=NOW,
                closeout={"active": False},
                bot_rounds=(bot_at,),
                recent_member_timestamps=(NOW - timedelta(seconds=5),),
                ledger_record={"weight": 0.6, "used_today": 2, "last_act_at": bot_at.isoformat()},
                window_seconds=60,
                max_bot_replies=3,
                owner_key="group:1",
                event_id="ev-1",
            ),
        )
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.reason, "turn_debt_active")
        self.assertGreaterEqual(blocked.debt_turns, 2)

        # Lower GroupSpeechLedger weight raises turn debt further
        ignored_ledger = evaluate_group_air_guard(
            "hard_debt",
            GroupAirGuardInput(
                reason="question",
                addressed=False,
                at=NOW,
                closeout={"active": False},
                bot_rounds=(bot_at,),
                recent_member_timestamps=(NOW - timedelta(seconds=8), NOW - timedelta(seconds=4)),
                ledger_record={"weight": 0.25, "used_today": 4, "last_act_at": bot_at.isoformat()},
                window_seconds=60,
                max_bot_replies=3,
                owner_key="group:1",
                event_id="ev-2",
            ),
        )
        self.assertFalse(ignored_ledger.allowed)
        self.assertGreater(ignored_ledger.debt_turns, blocked.debt_turns)

    def test_hard_debt_cold_group_silence_awareness_and_deterministic_quadratic_curve(self):
        # Last 10 member messages spaced 120s apart -> cold group detected
        cold_members = tuple(NOW - timedelta(seconds=120 * i) for i in range(10, 0, -1))
        snap = GroupAirGuardInput(
            reason="question",
            addressed=False,
            at=NOW,
            closeout={"active": False},
            bot_rounds=(),
            recent_member_timestamps=cold_members,
            ledger_record={"weight": 0.8, "used_today": 0, "last_act_at": ""},
            window_seconds=60,
            max_bot_replies=3,
            owner_key="group:cold",
            event_id="ev-cold-1",
        )
        d1 = evaluate_group_air_guard("hard_debt", snap)
        d2 = evaluate_group_air_guard("hard_debt", snap)
        self.assertEqual(d1, d2)
        self.assertTrue(d1.cold_group_detected)
        self.assertAlmostEqual(d1.avg_member_interval_seconds, 120.0)
        # Quadratic curve: 0.8^2 * 1.35 = 0.864
        self.assertAlmostEqual(d1.inspect_probability, 0.864, places=3)


class TestSmartGapQuotePolicy(unittest.TestCase):
    def test_classic_vs_smart_gap_distance_and_high_latency(self):
        self.assertEqual(DEFAULT_REPLY_QUOTE_POLICY, "classic")
        self.assertIn("smart_gap", REPLY_QUOTE_POLICY_REGISTRY)
        inputs = (("123456", "999"),)

        classic_cfg = {"reply_quote_enabled": True, "reply_quote_group_enabled": True, "reply_quote_policy": "classic"}
        self.assertEqual(
            quote_target(classic_cfg, text="好的", inputs=inputs, target_distance=0, response_latency_seconds=1.5),
            "123456",
        )

        smart_cfg = {**classic_cfg, "reply_quote_policy": "smart_gap"}
        # Adjacent & fast -> skip redundant quote
        self.assertEqual(
            quote_target(smart_cfg, text="好的", inputs=inputs, target_distance=0, response_latency_seconds=2.5),
            "",
        )
        # Gap >= 2 intervening messages -> force quote
        self.assertEqual(
            quote_target(smart_cfg, text="好的", inputs=inputs, target_distance=2, response_latency_seconds=2.5),
            "123456",
        )
        # High latency (>= 12s, e.g. 38s delay) -> force quote even at distance == 0 and short text!
        self.assertEqual(
            quote_target(
                {**smart_cfg, "reply_quote_skip_chars": 20},
                text="嗯",
                inputs=inputs,
                target_distance=0,
                response_latency_seconds=38.0,
            ),
            "123456",
        )

    def test_core_reply_outbound_passes_latency_and_distance(self):
        native_in = NativeConversationInput(
            event_id="987654",
            principal=NS(native_account_id="u1"),
            route=None,
            recipients=None,
            text="问一下",
            at=NOW - timedelta(seconds=38),
            role=None,
            instruction="inst",
        )
        event = NS(get_extra=lambda k, d=None: {"outbound_first_text_segment": 0}, platform_meta=NS(name="aiocqhttp"))
        prepared = {
            "channel": "group",
            "event_id": "987654",
            "native_input": native_in,
            "outbound_settings": {
                "component_order": "[]",
                "reply_quote_enabled": True,
                "reply_quote_group_enabled": True,
                "reply_quote_first_part_only": True,
                "reply_quote_skip_chars": 0,
                "reply_quote_policy": "smart_gap",
                "reply_mention_speaker_enabled": False,
            },
        }
        # 38s delay forces Reply even with distance=0
        msg = prepare_core_reply_outbound_message(event, prepared, "收到啦", segment_index=0, now=NOW)
        self.assertTrue(any(type(c).__name__ == "Reply" and str(c.id) == "987654" for c in msg.chain))

        # Fast 2s reply at distance=0 skips redundant Reply
        fast_prepared = {**prepared, "response_latency_seconds": 2.0, "reply_target_distance": 0}
        fast_msg = prepare_core_reply_outbound_message(event, fast_prepared, "收到啦", segment_index=0, now=NOW)
        fast_chain = getattr(fast_msg, "chain", ())
        self.assertFalse(any(type(c).__name__ == "Reply" for c in fast_chain))


class TestStructuralBracketCleanupAndExpressionPolicies(unittest.TestCase):
    def test_structural_bracket_cleanup_strips_narration_and_protects_kaomoji_numbers_quotes(self):
        self.assertFalse(ReplyTextPolicy().strip_action_brackets_enabled)
        self.assertIn(False, BRACKET_CLEANUP_REGISTRY)
        self.assertIn(True, BRACKET_CLEANUP_REGISTRY)

        # Disabled by default -> untouched
        off_policy = ReplyTextPolicy(strip_action_brackets_enabled=False)
        self.assertEqual(off_policy.clean_parts(("（轻轻叹了口气）好吧",)), ("（轻轻叹了口气）好吧",))

        on_policy = ReplyTextPolicy(strip_action_brackets_enabled=True)
        # Standalone / boundary Chinese narration brackets stripped via pure structure
        self.assertEqual(on_policy.clean_parts(("（轻轻叹了口气）那好吧",)), ("那好吧",))
        self.assertEqual(on_policy.clean_parts(("晚安啦（挥挥手）",)), ("晚安啦",))
        self.assertEqual(on_policy.clean_parts(("(笑了笑) 没事的",)), ("没事的",))
        self.assertEqual(on_policy.clean_parts(("好的。(点点头) 我马上看",)), ("好的。我马上看",))

        # Kaomoji strictly protected (pure symbol / non-Han structure)
        for kaomoji in (
            "好耶！(￣▽￣)",
            "太难了(╯°□°)╯",
            "开心(*^▽^*)",
            "无语(；一_一)",
            "生气(╬▔皿▔)╯",
            "呜呜(T_T)",
        ):
            self.assertEqual(on_policy.clean_parts((kaomoji,)), (kaomoji,), kaomoji)

        # Numbers, math, book titles, key-value, quotes, code, mid-clause appositives protected
        for protected_sample in (
            "第(1)步和（第2步）",
            "公式(a+b)等于(x+y)",
            "推荐（《三体》）",
            "时间（约10分钟）",
            "说明（备注：仅测试）",
            "她说“（轻声）别吵”",
            "代码 `(测试)` 保留",
            "这个模块（核心组件）负责路由",
        ):
            self.assertEqual(on_policy.clean_parts((protected_sample,)), (protected_sample,), protected_sample)

        # Whole message only a bracket -> never collapses to empty string
        self.assertEqual(strip_structural_action_brackets("（停顿）"), "（停顿）")

    def test_reply_length_preference_and_attention_drift_zone_a_and_cadence(self):
        self.assertEqual(DEFAULT_REPLY_LENGTH_PREFERENCE, "balanced")
        self.assertEqual(DEFAULT_ATTENTION_DRIFT_LEVEL, "off")
        self.assertIn("concise", REPLY_LENGTH_POLICY_REGISTRY)
        self.assertIn("subtle", ATTENTION_DRIFT_POLICY_REGISTRY)

        # Defaults emit 0 extra bytes in Zone A
        self.assertEqual(reply_length_instruction("balanced"), "")
        self.assertEqual(reply_length_instruction("custom"), "")
        self.assertEqual(attention_drift_instruction("off"), "")
        self.assertEqual(ReplyTextPolicy().instruction, "")

        concise_policy = text_policy({"reply_length_preference": "concise", "attention_drift_level": "subtle"})
        self.assertIn("简短聊天感", concise_policy.instruction)
        self.assertIn("绝不跑偏", concise_policy.instruction)
        for level in ("subtle", "lively"):
            drift_text = attention_drift_instruction(level)
            self.assertNotIn("活人网感", drift_text)
            self.assertNotIn("轻吐槽", drift_text)
            self.assertNotIn("活泼吐槽", drift_text)
        self.assertNotIn("真实陪伴感", reply_length_instruction("detailed"))

        # Dynamic passive_cadence linkage: 110-char reply triggers essay_drift in concise, not in balanced/detailed
        reply_110 = "今天天气真的挺舒服的，风吹过来凉凉的，路边的树叶沙沙响，我走着走着就顺手买了杯热拿铁慢慢喝着走回来，路上还遇到一只胖橘猫趴在长椅上晒太阳，看着就让人心情放松下来，晚上打算早点洗漱窝在沙发里听会儿歌。"
        self.assertGreater(len(reply_110), 90)
        self.assertLess(len(reply_110), 160)

        sig_concise = detect_passive_cadence_streaks(
            [reply_110], current_user_text="哈哈挺好", reply_length_preference="concise",
        )
        sig_balanced = detect_passive_cadence_streaks(
            [reply_110], current_user_text="哈哈挺好", reply_length_preference="balanced",
        )
        sig_practical = detect_passive_cadence_streaks(
            [reply_110], current_user_text="怎么配置 python 环境变量？", reply_length_preference="concise",
        )
        self.assertTrue(sig_concise.essay_drift_triggered)
        self.assertFalse(sig_balanced.essay_drift_triggered)
        self.assertFalse(sig_practical.essay_drift_triggered)

    def test_reply_settings_registers_and_validates_new_fields_with_legacy_compat(self):
        fields = reply_settings.configuration_fields(SegmentationPolicy(), False, 0.5)
        field_ids = {f.field_id for f in fields}
        for expected in (
            "conversation.presentation.group_air_guard_mode",
            "conversation.presentation.reply_quote_policy",
            "conversation.presentation.strip_action_brackets_enabled",
            "conversation.presentation.reply_length_preference",
            "conversation.presentation.attention_drift_level",
        ):
            self.assertIn(expected, field_ids)

        defaults = {f.field_id.removeprefix("conversation.presentation."): f.default for f in fields}
        self.assertEqual(defaults["group_debounce_preset"], "standard")
        self.assertEqual(defaults["group_air_guard_mode"], "prompt_hint")
        self.assertEqual(defaults["reply_quote_policy"], "classic")
        self.assertIs(defaults["strip_action_brackets_enabled"], False)
        self.assertEqual(defaults["reply_length_preference"], "balanced")
        self.assertEqual(defaults["attention_drift_level"], "off")
        reply_settings.validate(defaults)

        # Legacy snapshot missing the new optional keys still validates cleanly
        legacy = dict(defaults)
        for key in ("group_air_guard_mode", "reply_quote_policy", "strip_action_brackets_enabled",
                    "reply_length_preference", "attention_drift_level"):
            legacy.pop(key)
        reply_settings.validate(legacy)


class TestFourCommunityFixes(unittest.IsolatedAsyncioTestCase):
    async def test_1243_host_wakeup_event_transparent_passthrough(self):
        wakeup_event = NS(
            event_kind="agent_wakeup",
            source="cron",
            unified_msg_origin="qq:FriendMessage:1001",
            get_extra=lambda k, d=None: None,
            stop_event=Mock(side_effect=AssertionError("wakeup event must never be stopped")),
        )
        normal_event = NS(event_kind="message")
        self.assertTrue(ENTRY._is_host_wakeup_event(wakeup_event))
        self.assertFalse(ENTRY._is_host_wakeup_event(normal_event))

        plugin = ENTRY.PrivateCompanionV2StagingPlugin.__new__(ENTRY.PrivateCompanionV2StagingPlugin)
        plugin.staging = NS(
            receive_notice=AsyncMock(side_effect=AssertionError("must not intercept wakeup")),
            observe_group_early=AsyncMock(side_effect=AssertionError("must not intercept wakeup")),
            handles_binding=Mock(side_effect=AssertionError("must not intercept wakeup")),
            claims=Mock(side_effect=AssertionError("must not intercept wakeup")),
            observe_context_reset=AsyncMock(side_effect=AssertionError("must not intercept wakeup")),
        )
        req = NS(system_prompt="HOST_CRON_PROMPT", contexts=[])
        await plugin.observe_companion_recall(wakeup_event)
        await plugin.observe_companion_group_early(wakeup_event)
        await plugin.receive_companion_binding(wakeup_event)
        await plugin.receive_companion_message(wakeup_event)
        await plugin.prepare_companion_core_request(wakeup_event, req)
        await plugin.guard_companion_core_delivery(wakeup_event)
        await plugin.observe_companion_context_reset(wakeup_event)
        self.assertEqual(req.system_prompt, "HOST_CRON_PROMPT")

    def test_1283_windows_long_path_normalization_short_temp_and_clear_error(self):
        win_norm = backup_mod.normalize_windows_long_path(r"D:\deep\folder\file.sqlite3", force_windows=True)
        self.assertTrue(str(win_norm).startswith("\\\\?\\"))
        # Idempotent
        self.assertEqual(backup_mod.normalize_windows_long_path(win_norm, force_windows=True), win_norm)
        # UNC path
        unc_norm = backup_mod.normalize_windows_long_path(r"\\server\share\a\b", force_windows=True)
        self.assertTrue(str(unc_norm).startswith("\\\\?\\UNC\\"))
        # Short scratch prefix saves > 34 chars vs legacy `.companion-v2-<32hex>.<12hex>.tmp`
        self.assertEqual(backup_mod.SCRATCH_TEMP_PREFIX, ".bk-")
        self.assertLessEqual(len(f"{backup_mod.SCRATCH_TEMP_PREFIX}{'a' * 12}.tmp"), 20)
        # Clear MAX_PATH error message
        err = OSError(errno.ENAMETOOLONG, "File name too long", "C:\\" + "a" * 280)
        msg = backup_mod._format_backup_os_error(err)
        self.assertIn("MAX_PATH", msg)
        self.assertIn("260", msg)

    def test_1276_media_only_observation_and_learning_truncation_recovery(self):
        # Part A: pure media input preserves structured placeholder
        img_only = NS(text="   ", images=(NS(caption="夕阳下的海边"),), audios=(), videos=(), forwards=())
        placeholder = _media_only_observation_text(img_only)
        self.assertIn("[图片]", placeholder)
        self.assertIn("夕阳下的海边", placeholder)

        voice_only = NS(text="", images=(), audios=(NS(transcript="晚点一起吃饭"),), videos=(), forwards=())
        self.assertIn("[语音]", _media_only_observation_text(voice_only))
        self.assertIn("晚点一起吃饭", _media_only_observation_text(voice_only))

        truly_empty = NS(text="  ", images=(), audios=(), videos=(), forwards=())
        self.assertEqual(_media_only_observation_text(truly_empty), "")

        # Part B: MAX_SIGNALS_PER_RUN tuned to 7 + truncated JSON salvage
        self.assertEqual(learning.MAX_SIGNALS_PER_RUN, 7)
        self.assertEqual(learning.MODE_SIGNAL_CAPS["aggressive"], 7)

        valid_signal = {
            "dimension": "sentence_rhythm",
            "observation": "喜欢用短句自然接话",
            "proposal": "回复保持轻松简短",
            "applicability": {
                "channels": ["private"],
                "relationship_stages": ["familiar"],
                "emotion_gates": ["normal"],
                "intent": "casual",
                "keywords": ["日常"],
            },
            "confidence": 0.85,
            "evidence_handles": ["ev-1"],
            "expression": {
                "kind": "style",
                "situation": "日常闲聊",
                "pattern": "先接话再补一句",
                "avoid": "避免写成模板总结",
            },
        }
        full_prefix = json.dumps({"summary": "短句节奏", "signals": [valid_signal]}, ensure_ascii=False)
        # Truncate mid-way through a second signal object
        truncated = full_prefix[:-2] + ', {"dimension": "emoji", "observation": "切到一半的未完成字段'
        parsed = learning.parse_output(
            truncated, allowed_evidence={"ev-1"}, tolerate_invalid_signals=True,
        )
        self.assertEqual(parsed.summary, "短句节奏")
        self.assertEqual(len(parsed.signals), 1)
        self.assertEqual(parsed.signals[0].dimension, "sentence_rhythm")

    def test_1275_no_dispatch_observer_denoising_and_per_session_rate_limit(self):
        _NO_DISPATCH_OBSERVER_WARNED_SESSIONS.clear()
        # 1. Non-tool turn -> DEBUG only (no WARNING spam)
        no_tool_req = NS(func_tool=NS(tools=[]))
        no_tool_event = NS(
            unified_msg_origin="qq:FriendMessage:non-tool-1",
            get_extra=lambda k, d=None: (
                {"_active_provider_request": no_tool_req}
                if k == CORE_REPLY_CONTEXT_EXTRA else None
            ),
        )
        with self.assertLogs("astrbot_host.core_reply_turn_gate", level="DEBUG") as logs:
            self.assertIsNone(install_core_reply_turn(no_tool_event, None))
        self.assertFalse(any("WARNING" in line for line in logs.output))
        self.assertTrue(any("no_dispatch_observer" in line for line in logs.output))

        # 2. Tool-bearing turn without observer -> WARNING only on first turn per session, DEBUG thereafter
        tool_req = NS(func_tool=NS(tools=[NS(name="some_tool")]))
        tool_event = NS(
            unified_msg_origin="qq:FriendMessage:tool-session-1",
            get_extra=lambda k, d=None: (
                {"_active_provider_request": tool_req}
                if k == CORE_REPLY_CONTEXT_EXTRA else None
            ),
        )
        with self.assertLogs("astrbot_host.core_reply_turn_gate", level="DEBUG") as first_logs:
            self.assertIsNone(install_core_reply_turn(tool_event, None))
        self.assertEqual(sum(1 for line in first_logs.output if "WARNING" in line), 1)

        with self.assertLogs("astrbot_host.core_reply_turn_gate", level="DEBUG") as second_logs:
            self.assertIsNone(install_core_reply_turn(tool_event, None))
        self.assertEqual(sum(1 for line in second_logs.output if "WARNING" in line), 0)
        self.assertTrue(any("DEBUG" in line and "no_dispatch_observer" in line for line in second_logs.output))


class TestGroupBareImageDebounceMerge(unittest.IsolatedAsyncioTestCase):
    @staticmethod
    def _make_bare_image_event(sender="4427", message_id="img-1", *, sub_type="0", temp_path=None):
        img = NS(type="Image", file=temp_path or "file:///tmp/palette.png", url="https://example.invalid/p.png", subType=sub_type)
        raw_seg = {"type": "image", "data": {"file": "palette.png", "sub_type": sub_type}}
        msg = NS(
            type=NS(value="GroupMessage"),
            message=[img],
            message_id=message_id,
            sender=NS(user_id=sender, nickname="Tester"),
            message_str="",
            raw_message={"message": [raw_seg]},
        )
        tracked = {temp_path} if temp_path else set()
        return NS(
            message_obj=msg,
            message_str="",
            created_at=1_700_000_000,
            is_at_or_wake_command=False,
            _temporary_local_files=tracked,
            track_temporary_local_file=lambda p: tracked.add(p),
            untrack_temporary_local_file=lambda p: tracked.discard(p),
        )

    @staticmethod
    def _make_mention_text_event(text, *, sender="4427", bot_id="1973", message_id="txt-2"):
        at_part = NS(type="At", qq=bot_id)
        plain_part = NS(type="Plain", text=text)
        msg = NS(
            type=NS(value="GroupMessage"),
            message=[at_part, plain_part],
            message_id=message_id,
            sender=NS(user_id=sender, nickname="Tester"),
            message_str=text,
            raw_message={
                "message": [
                    {"type": "at", "data": {"qq": bot_id}},
                    {"type": "text", "data": {"text": text}},
                ]
            },
        )
        tracked: set[str] = set()
        return NS(
            message_obj=msg,
            message_str=text,
            created_at=1_700_000_001,
            is_at_or_wake_command=True,
            _temporary_local_files=tracked,
            track_temporary_local_file=lambda p: tracked.add(p),
            untrack_temporary_local_file=lambda p: tracked.discard(p),
        )

    async def test_bare_image_plus_1_3s_mention_caption_coalesces_under_smart_natural(self):
        import asyncio as _asyncio
        from astrbot_host.group_admission import group_trigger_facts
        from astrbot_host.group_debounce import (
            apply_group_debounced_merge,
            group_bare_image_attachments,
            group_debounce_text,
        )

        now = [0.0]
        smart = GroupDebounceSettings.from_preset("smart_natural")
        manager = GroupDebounce(clock=lambda: now[0])
        resolved = manager.resolve_target_policy("group-0619", smart)
        self.assertTrue(resolved.enabled)
        self.assertEqual(resolved.preset, "smart_natural")

        # 1. t=0.0s: bare image arrives (no text) -> enters 4s debounce wait
        img_event = self._make_bare_image_event(temp_path="/tmp/s2_palette_test.png")
        self.assertIsNone(group_debounce_text(img_event, account_id="1973"))
        bare_input = group_bare_image_attachments(img_event, account_id="1973")
        self.assertIsNotNone(bare_input)
        bare_attachments, bare_addressed = bare_input
        self.assertEqual(len(bare_attachments), 1)
        self.assertFalse(bare_addressed)

        manager.observe(
            "group-0619", "4427", eligible=True, event_id="ev-img",
            policy=resolved.policy, high_intensity=resolved.high_intensity,
        )
        img_res = manager.reserve_group(
            "group-0619", "4427", img_event, "",
            event_id="ev-img", priority=0, policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            attachments=bare_attachments, is_bare_image=True, settings=resolved.settings,
        )
        self.assertIsNotNone(img_res)
        self.assertAlmostEqual(img_res.pending.settle_override_seconds, 4.0)
        self.assertTrue(manager.has_pending_bare_image("group-0619", "4427"))

        # 2. t=0.5s: another member chats -> must NOT flush or hijack 4427's bare image!
        now[0] = 0.5
        other_ev = NS(
            message_obj=NS(
                type=NS(value="GroupMessage"),
                message=[NS(type="Plain", text="路过打个招呼")],
                message_id="other-1",
                sender=NS(user_id="9999", nickname="Peer"),
                message_str="路过打个招呼",
            ),
            message_str="路过打个招呼",
            created_at=1_700_000_000,
        )
        manager.observe(
            "group-0619", "9999", eligible=True, event_id="ev-other",
            policy=resolved.policy, high_intensity=resolved.high_intensity,
        )
        other_res = manager.reserve_group(
            "group-0619", "9999", other_ev, "路过打个招呼",
            event_id="ev-other", priority=0, policy=resolved.policy,
            high_intensity=resolved.high_intensity, settings=resolved.settings,
        )
        self.assertIsNotNone(other_res)
        self.assertTrue(manager.has_pending_bare_image("group-0619", "4427"))
        self.assertFalse(img_res.pending.force_ready)

        # 3. t=1.3s: same speaker sends @bot follow-up caption -> merges into same bucket!
        now[0] = 1.3
        txt_event = self._make_mention_text_event(" 这张图里的配色你觉得怎么样？")
        txt_input = group_debounce_text(txt_event, account_id="1973")
        self.assertEqual(txt_input, (" 这张图里的配色你觉得怎么样？", True))
        manager.observe(
            "group-0619", "4427", eligible=True, event_id="ev-txt",
            policy=resolved.policy, high_intensity=resolved.high_intensity,
        )
        txt_res = manager.reserve_group(
            "group-0619", "4427", txt_event, txt_input[0],
            event_id="ev-txt", priority=1, policy=resolved.policy,
            high_intensity=resolved.high_intensity, settings=resolved.settings,
        )
        self.assertIsNotNone(txt_res)
        self.assertIs(txt_res.pending, img_res.pending)
        self.assertLessEqual(txt_res.pending.settle_override_seconds, 1.8)
        self.assertEqual(await manager.wait_for_quiet(img_res, img_event), "superseded")

        # 4. t=3.2s (1.3s + 1.8s fast mention cap): ready -> finish and merge!
        now[0] = 3.2
        self.assertEqual(await manager.wait_for_quiet(txt_res, txt_event), "ready")
        entries = await manager.finish(txt_res, txt_event)
        self.assertEqual(len(entries), 2)
        partition = manager.partition_entries_by_owner(
            entries, txt_event, preserve_native_address=True, account_id="1973",
        )
        self.assertEqual(len(partition.owner_entries), 2)
        self.assertEqual(partition.peer_context_records, ())
        self.assertEqual(partition.owner_text, "这张图里的配色你觉得怎么样？")
        self.assertTrue(apply_group_debounced_merge(txt_event, partition, account_id="1973"))

        # Verify winning event carries At + Plain + carried Image + raw image + transferred temp file!
        part_kinds = [getattr(p, "type", None) for p in txt_event.message_obj.message]
        self.assertEqual(part_kinds, ["At", "Plain", "Image"])
        self.assertEqual(txt_event.message_str, "这张图里的配色你觉得怎么样？")
        self.assertIn("/tmp/s2_palette_test.png", txt_event._temporary_local_files)
        self.assertNotIn("/tmp/s2_palette_test.png", img_event._temporary_local_files)
        facts = group_trigger_facts(txt_event, "1973")
        self.assertTrue(facts["mentioned"])
        self.assertTrue(facts["has_image"])
        await manager.close()

    async def test_bare_image_timeout_without_caption_and_sticker_exclusion(self):
        from astrbot_host.group_debounce import group_bare_image_attachments

        # Pure QQ sticker (sub_type="1") must NOT enter bare-image wait
        sticker_ev = self._make_bare_image_event(sub_type="1", message_id="stk-1")
        self.assertIsNone(group_bare_image_attachments(sticker_ev, account_id="1973"))

        # Bare image with no follow-up text settles cleanly after 4.0s without crashing
        now = [0.0]
        smart = GroupDebounceSettings.from_preset("smart_natural")
        manager = GroupDebounce(clock=lambda: now[0])
        resolved = manager.resolve_target_policy("group-0619", smart)
        img_event = self._make_bare_image_event(message_id="img-alone")
        bare_attachments, _ = group_bare_image_attachments(img_event, account_id="1973")
        res = manager.reserve_group(
            "group-0619", "4427", img_event, "",
            event_id="ev-alone", priority=0, policy=resolved.policy,
            high_intensity=resolved.high_intensity,
            attachments=bare_attachments, is_bare_image=True, settings=resolved.settings,
        )
        self.assertIsNotNone(res)
        now[0] = 4.1
        self.assertEqual(await manager.wait_for_quiet(res, img_event), "ready")
        entries = await manager.finish(res, img_event)
        self.assertEqual(len(entries), 1)
        partition = manager.partition_entries_by_owner(entries, img_event, preserve_native_address=False, account_id="1973")
        self.assertEqual(len(partition.owner_entries), 1)
        self.assertEqual(partition.owner_text, "")
        await manager.close()


if __name__ == "__main__":
    unittest.main()
