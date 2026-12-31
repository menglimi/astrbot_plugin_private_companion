"""Regression tests for group freshness gate, Zone C eavesdrop framing,
Laya reply_now dynamic cooldown, 10s same-sender burst merge, debounce iron rules,
same-target anti-repeat guard, and private burst probabilistic quoting.
"""

from __future__ import annotations

import ast
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from astrbot_host.core_reply_outbound import GroupScrollDistanceTracker
from astrbot_host.core_reply_segmentation import (
    core_stream_requires_buffering,
    run_post_gen_freshness_gate_for_event,
)
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
)
from astrbot_host.private_debounce import Policy as DebouncePolicy
from astrbot_host.private_debounce import PrivateDebounce
from companion_v2.conversation.group_context import (
    GROUP_EAVESDROP_NON_RECIPIENT_HEADER,
    build_group_eavesdrop_non_recipient_framing,
)
from companion_v2.conversation.group_interjection import (
    GROUP_INTERJECT_STYLE_PRESETS,
    compute_dynamic_interjection_cooldown,
    evaluate_reply_now_naturalness,
    resolve_interjection_preset,
)
from companion_v2.conversation.group_view_rhythm import (
    private_burst_quote_probability,
    should_attach_private_burst_quote,
    should_buffer_unmentioned_group_first_bubble,
)
from companion_v2.conversation.participation import (
    CONFIG_DEFAULTS as GROUP_PARTICIPATION_DEFAULTS,
    CONFIG_LIMITS as GROUP_PARTICIPATION_LIMITS,
)
from companion_v2.conversation.passive_cadence import (
    SAME_TARGET_ANTIREPEAT_HEADER,
    SameTargetReplyTracker,
    build_same_target_antirepeat_cue,
)
from companion_v2.conversation.reply_settings import (
    GROUP_RHYTHM_DEFAULTS,
    INFLIGHT_BURST_DEFAULTS,
    OUTBOUND_DEFAULTS,
)
from companion_v2.decision.prompt import decision_questions, render_group_reply_now_state


REPO_ROOT = Path(__file__).resolve().parents[1]


class _FakeEvent:
    def __init__(self, *, text: str = "", sender_id: str = "u1", message_id: str = "m1", parts=()):
        self.message_str = text
        self.created_at = 1000.0
        self._extras: dict = {}
        self.message_obj = SimpleNamespace(
            sender=SimpleNamespace(user_id=sender_id, nickname=f"User-{sender_id}"),
            message_id=message_id,
            message=list(parts),
            type="FriendMessage",
        )

    def get_extra(self, key, default=None):
        return self._extras.get(key, default)

    def set_extra(self, key, value):
        self._extras[key] = value


class GroupFreshnessAndAddresseeTests(unittest.IsolatedAsyncioTestCase):
    def test_companion_v2_has_zero_astrbot_imports(self):
        legacy_upstream_exceptions = {
            "companion_v2/conversation/request_assembly_inspector.py",
            "companion_v2/decision/port.py",
            "companion_v2/references/prompt_adapter.py",
        }
        for py_file in (REPO_ROOT / "companion_v2").rglob("*.py"):
            rel = py_file.relative_to(REPO_ROOT).as_posix()
            if rel.startswith("companion_v2/adapters/") or rel in legacy_upstream_exceptions:
                continue
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertFalse(
                            alias.name.startswith(("astrbot", "astrbot_host")),
                            f"{py_file} imports {alias.name}",
                        )
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertFalse(
                        node.module.startswith(("astrbot", "astrbot_host")),
                        f"{py_file} imports from {node.module}",
                    )

    async def test_unmentioned_first_bubble_buffer_and_post_gen_freshness_gate(self):
        self.assertTrue(
            should_buffer_unmentioned_group_first_bubble(
                channel="group",
                freshness_gate_enabled=True,
                is_directly_addressed=False,
            )
        )
        self.assertFalse(
            should_buffer_unmentioned_group_first_bubble(
                channel="group",
                freshness_gate_enabled=True,
                is_directly_addressed=True,
            )
        )
        self.assertFalse(
            should_buffer_unmentioned_group_first_bubble(
                channel="private",
                freshness_gate_enabled=True,
                is_directly_addressed=False,
            )
        )

        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from companion_v2.conversation.segmentation import SegmentationPolicy

        base_settings = {"streaming": True, "streaming_mode": "incremental", "group_post_gen_freshness_gate_enabled": True}
        seg_policy = SegmentationPolicy(enabled=True, streaming_mode="incremental")
        unmentioned_prepared = {
            "channel": "group",
            "presentation_settings": base_settings,
            "segmentation_policy": seg_policy,
            "group_trigger": {"mentioned": False, "quoted_bot": False, "native_wakeup": False},
            "group_admission": {"reason": "natural_view"},
        }
        mentioned_prepared = {
            "channel": "group",
            "presentation_settings": base_settings,
            "segmentation_policy": seg_policy,
            "group_trigger": {"mentioned": True, "quoted_bot": False, "native_wakeup": False},
            "group_admission": {"reason": "mention"},
        }
        ev_unm = _FakeEvent(text="中午吃什么", sender_id="u1", message_id="m0")
        ev_unm.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": unmentioned_prepared, "_reply_segmentation": {"policy": seg_policy}})
        ev_men = _FakeEvent(text="@bot 中午吃什么", sender_id="u1", message_id="m0")
        ev_men.set_extra(CORE_REPLY_CONTEXT_EXTRA, {"prepared": mentioned_prepared, "_reply_segmentation": {"policy": seg_policy}})
        self.assertTrue(core_stream_requires_buffering(ev_unm))
        self.assertFalse(core_stream_requires_buffering(ev_men))

        tracker = GroupScrollDistanceTracker()
        tracker.observe_message("grp-1", message_id="m0", sender_id="u1", display_name="Alice", text="中午吃什么")
        tracker.observe_message("grp-1", message_id="m1", sender_id="u2", display_name="Bob", text="刚官宣新版本更新啦")
        tracker.observe_message("grp-1", message_id="m2", sender_id="u3", display_name="Cara", text="快去看更新公告")
        tracker.observe_message("grp-1", message_id="m3", sender_id="u4", display_name="Dave", text="太强了这个新角色")

        event = _FakeEvent(text="中午吃什么", sender_id="u1", message_id="m0")
        prepared = {
            **unmentioned_prepared,
            "context": SimpleNamespace(key="grp-1", scope=SimpleNamespace(native_scope_id="grp-1")),
            "group_scroll_key": "grp-1",
            "text": "中午吃什么",
            "event_id": "m0",
            "group_inbound_seq": 1,
        }
        core = {
            "prepared": prepared,
            "_turn_started_monotonic": 100.0,
            "_post_gen_elapsed_seconds": 25.0,
        }

        async def _stale_laya(_state_json: str, _questions: dict):
            return {"still_fits": {"choice": "stale", "probability": 0.12}}

        cancelled_cores: list = []

        async def _fake_cancel(target_core):
            cancelled_cores.append(target_core)

        with (
            patch("astrbot_host.core_reply_outbound.group_scroll_distance_tracker", return_value=tracker),
            patch(
                "astrbot_host.core_reply_segmentation._resolve_freshness_laya_evaluator",
                return_value=_stale_laya,
            ),
            patch(
                "astrbot_host.core_reply_segmentation.cancel_core_voice_segment_prefetch",
                side_effect=_fake_cancel,
            ),
        ):
            keep = await run_post_gen_freshness_gate_for_event(
                event,
                "我觉得今天吃拉面不错呀",
                core=core,
                prepared=prepared,
            )

        self.assertFalse(keep)
        self.assertTrue(core.get("post_gen_freshness_discarded"))
        self.assertTrue(core.get("silent_suppressed"))
        self.assertEqual(len(cancelled_cores), 1)

        mentioned_core = {
            "prepared": {**mentioned_prepared, "context": prepared["context"], "event_id": "m0", "group_inbound_seq": 1},
            "_post_gen_elapsed_seconds": 25.0,
        }
        with (
            patch("astrbot_host.core_reply_outbound.group_scroll_distance_tracker", return_value=tracker),
            patch(
                "astrbot_host.core_reply_segmentation._resolve_freshness_laya_evaluator",
                return_value=_stale_laya,
            ),
        ):
            keep_mentioned = await run_post_gen_freshness_gate_for_event(
                event,
                "直接回应你",
                core=mentioned_core,
                prepared=mentioned_core["prepared"],
            )
        self.assertTrue(keep_mentioned)

    def test_zone_c_group_eavesdrop_non_recipient_framing(self):
        cue = build_group_eavesdrop_non_recipient_framing(
            enabled=True,
            channel="group",
            is_directly_addressed=False,
            speaker_label="小明",
            talking_to="小明 -> 小红",
        )
        self.assertTrue(cue.startswith(GROUP_EAVESDROP_NON_RECIPIENT_HEADER))
        self.assertIn("小明", cue)
        self.assertIn("小红", cue)
        self.assertIn("并不是直接@你", cue)

        self.assertEqual(
            build_group_eavesdrop_non_recipient_framing(
                enabled=True, channel="group", is_directly_addressed=True, speaker_label="小明",
            ),
            "",
        )
        self.assertEqual(
            build_group_eavesdrop_non_recipient_framing(
                enabled=True, channel="private", is_directly_addressed=False, speaker_label="小明",
            ),
            "",
        )
        self.assertEqual(
            build_group_eavesdrop_non_recipient_framing(
                enabled=False, channel="group", is_directly_addressed=False, speaker_label="小明",
            ),
            "",
        )

    def test_laya_reply_now_dynamic_decay_and_presets(self):
        preset = resolve_interjection_preset("tsundere_restrained")
        self.assertEqual(preset.soft_daily_cap, 10)
        self.assertEqual(preset.base_interval_minutes, 18)
        self.assertTrue(preset.dynamic_decay_enabled)
        self.assertAlmostEqual(preset.reply_now_threshold, 0.62, places=2)
        self.assertIn("tsundere_restrained", GROUP_INTERJECT_STYLE_PRESETS)

        self.assertEqual(GROUP_PARTICIPATION_DEFAULTS["group_interject_style_preset"], "classic")
        self.assertFalse(GROUP_PARTICIPATION_DEFAULTS["group_interject_dynamic_decay_enabled"])
        self.assertEqual(GROUP_PARTICIPATION_LIMITS["group_interject_max_daily"], (0, 200))

        base_at = datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
        gate0 = compute_dynamic_interjection_cooldown(
            base_interval_seconds=18 * 60,
            recent_act_timestamps=(),
            at=base_at,
            used_today=0,
            soft_daily_cap=10,
            base_reply_now_threshold=0.62,
            preset_id="tsundere_restrained",
        )
        gate1 = compute_dynamic_interjection_cooldown(
            base_interval_seconds=18 * 60,
            recent_act_timestamps=(base_at - timedelta(minutes=40),),
            at=base_at,
            used_today=1,
            soft_daily_cap=10,
            base_reply_now_threshold=0.62,
            preset_id="tsundere_restrained",
        )
        gate2 = compute_dynamic_interjection_cooldown(
            base_interval_seconds=18 * 60,
            recent_act_timestamps=(base_at - timedelta(minutes=50), base_at - timedelta(minutes=25)),
            at=base_at,
            used_today=2,
            soft_daily_cap=10,
            base_reply_now_threshold=0.62,
            preset_id="tsundere_restrained",
        )
        self.assertGreater(gate1.effective_cooldown_seconds, gate0.effective_cooldown_seconds)
        self.assertGreater(gate2.effective_cooldown_seconds, gate1.effective_cooldown_seconds)
        self.assertGreater(gate2.effective_reply_now_threshold, gate0.effective_reply_now_threshold)

        allow_ok, reason_ok = evaluate_reply_now_naturalness(0.75, gate=gate0, choice="reply_now")
        self.assertTrue(allow_ok)
        self.assertEqual(reason_ok, "reply_now_natural")
        allow_no, reason_no = evaluate_reply_now_naturalness(0.95, gate=gate0, choice="stay_silent")
        self.assertFalse(allow_no)
        self.assertEqual(reason_no, "laya_stay_silent")

        gate_over = compute_dynamic_interjection_cooldown(
            base_interval_seconds=18 * 60,
            recent_act_timestamps=(),
            at=base_at,
            used_today=14,
            soft_daily_cap=10,
            base_reply_now_threshold=0.62,
            preset_id="tsundere_restrained",
        )
        self.assertTrue(gate_over.over_soft_cap)
        self.assertGreater(gate_over.effective_reply_now_threshold, 0.75)
        allow_over_mid, _ = evaluate_reply_now_naturalness(0.68, gate=gate_over, choice="reply_now")
        self.assertFalse(allow_over_mid)
        allow_over_high, _ = evaluate_reply_now_naturalness(0.95, gate=gate_over, choice="reply_now")
        self.assertTrue(allow_over_high)

        qs = decision_questions(
            {
                "scope_kind": "group",
                "group_participation_policy": {
                    "peer_framing_enabled": True,
                    "dynamic_decay_enabled": True,
                    "interjection_enabled": True,
                },
            },
            {"action": True},
        )
        self.assertIn("reply_now", qs)
        rendered = render_group_reply_now_state("今天好热闹", talking_to="A -> B")
        self.assertIn("reply_now", rendered)

    def test_10s_same_sender_inflight_burst_cancel_and_merge(self):
        now = [100.0]
        coordinator = PreFirstTokenSteeringCoordinator(clock=lambda: now[0])
        ev1 = _FakeEvent(text="今天下班去", sender_id="user_a", message_id="m1")
        handle = coordinator.begin_turn(
            "group:g1",
            turn_id="t1",
            channel="group",
            speaker_id="user_a",
            initial_text="今天下班去",
            event=ev1,
            event_id="m1",
        )

        now[0] = 105.0
        classic_dec = coordinator.try_interrupt(
            "group:g1",
            sender_id="user_a",
            text="吃火锅怎么样",
            event_id="m2",
            same_sender_burst_merge_enabled=False,
        )
        self.assertFalse(classic_dec.interrupted)
        self.assertEqual(classic_dec.block_reason, SteeringBlockReason.GROUP_THINKING_IN_FLIGHT)

        dec1 = coordinator.try_interrupt(
            "group:g1",
            sender_id="user_a",
            text="吃火锅怎么样",
            event_id="m2",
            same_sender_burst_merge_enabled=True,
            same_sender_burst_window_seconds=10.0,
        )
        self.assertTrue(dec1.interrupted)
        self.assertIn("今天下班去", dec1.merged_text)
        self.assertIn("吃火锅怎么样", dec1.merged_text)

        ev2 = _FakeEvent(text="吃火锅怎么样", sender_id="user_a", message_id="m2")
        rerun = coordinator.begin_rerun(handle, event=ev2, event_id="m2")
        now[0] = 108.0
        fake_img = SimpleNamespace(type="Image", url="https://example.com/menu.jpg")
        dec2 = coordinator.try_interrupt(
            "group:g1",
            sender_id="user_a",
            text="",
            event_id="m3",
            same_sender_burst_merge_enabled=True,
            same_sender_burst_window_seconds=10.0,
            incoming_attachments=(fake_img,),
        )
        self.assertTrue(dec2.interrupted)
        self.assertEqual(len(rerun.merged_attachments), 1)
        self.assertIs(rerun.merged_attachments[0], fake_img)

        ev3 = _FakeEvent(text="merged", sender_id="user_a", message_id="m3")
        rerun2 = coordinator.begin_rerun(rerun, event=ev3, event_id="m3")
        dec_other = coordinator.try_interrupt(
            "group:g1",
            sender_id="user_b",
            text="我也在",
            event_id="m4",
            same_sender_burst_merge_enabled=True,
            same_sender_burst_window_seconds=10.0,
        )
        self.assertFalse(dec_other.interrupted)
        self.assertEqual(dec_other.block_reason, SteeringBlockReason.UNRELATED_SENDER)

        self.assertTrue(rerun2.claim_first_bubble())
        dec_after = coordinator.try_interrupt(
            "group:g1",
            sender_id="user_a",
            text="补充一句",
            event_id="m5",
            same_sender_burst_merge_enabled=True,
            same_sender_burst_window_seconds=10.0,
        )
        self.assertFalse(dec_after.interrupted)
        self.assertEqual(dec_after.block_reason, SteeringBlockReason.FIRST_BUBBLE_EMITTED)

    def test_debounce_iron_rules_antirepeat_and_private_burst_quote(self):
        now = [100.0]
        policy = DebouncePolicy(enabled=True, min_seconds=3.0, max_seconds=5.0, total_seconds=12.0)
        debounce = PrivateDebounce(policy=policy, clock=lambda: now[0], log_enabled=False)

        ev_text = _FakeEvent(text="你猜我刚才看到什么了", message_id="m1")
        r1 = debounce.reserve("u1", ev_text, "你猜我刚才看到什么了", received_at=100.0, policy_override=policy)
        old_deadline = r1.pending.latest_received + debounce._quiet_for(r1.pending)

        now[0] = 102.0
        sticker_part = SimpleNamespace(type="Image", subType=1, summary="[动画表情]", file="stk.gif")
        ev_stk = _FakeEvent(text="", message_id="m2", parts=(sticker_part,))
        r2 = debounce.reserve("u1", ev_stk, "", received_at=102.0, attachments=(sticker_part,))
        self.assertIsNotNone(r2)
        self.assertEqual(len(r2.pending.entries), 2)
        self.assertIsNotNone(r2.pending.settle_deadline)
        self.assertLessEqual(r2.pending.settle_deadline, old_deadline)
        self.assertEqual(r2.pending.latest_received, 100.0)

        now[0] = 106.0
        ev_late = _FakeEvent(text="补充一句", message_id="m3")
        r3 = debounce.reserve("u1", ev_late, "补充一句", received_at=106.0)
        self.assertIsNotNone(r3)
        self.assertTrue(r3.pending.expired_ready)
        self.assertLessEqual(r3.pending.settle_deadline, 106.0)
        self.assertEqual(len(r3.pending.entries), 3)

        tracker = SameTargetReplyTracker(ttl_seconds=180.0)
        tracker.record("grp-1", "m-target-1", "今晚确实挺冷的记得多穿件外套", now_ts=100.0)
        prev = tracker.lookup("grp-1", "m-target-1", now_ts=120.0)
        self.assertTrue(prev)
        cue = build_same_target_antirepeat_cue(prev)
        self.assertTrue(cue.startswith(SAME_TARGET_ANTIREPEAT_HEADER))
        self.assertIn("今晚确实挺冷的", cue)
        self.assertEqual(tracker.lookup("grp-1", "m-target-2", now_ts=120.0), "")

        single_p = private_burst_quote_probability(previous_burst=1, target_distance=0)
        self.assertLess(single_p, 0.05)
        burst_earlier_p = private_burst_quote_probability(previous_burst=3, target_distance=1)
        self.assertGreaterEqual(burst_earlier_p, 0.50)
        burst_deep_p = private_burst_quote_probability(previous_burst=4, target_distance=2)
        self.assertGreaterEqual(burst_deep_p, 0.85)
        attached, prob = should_attach_private_burst_quote(
            seed_key="priv-1", target_id="m1", previous_burst=4, target_distance=2,
        )
        self.assertGreaterEqual(prob, 0.85)
        self.assertIsInstance(attached, bool)

    def test_backward_compatible_defaults(self):
        # Tier-1 bugfix guards default ON; optional behavioral quote remains opt-in.
        self.assertTrue(GROUP_RHYTHM_DEFAULTS["group_eavesdrop_non_recipient_framing_enabled"])
        self.assertTrue(INFLIGHT_BURST_DEFAULTS["inflight_same_sender_burst_merge_enabled"])
        self.assertEqual(INFLIGHT_BURST_DEFAULTS["inflight_same_sender_burst_window_seconds"], 10)
        self.assertFalse(OUTBOUND_DEFAULTS["private_burst_probabilistic_quote_enabled"])
        self.assertTrue(OUTBOUND_DEFAULTS["same_target_antirepeat_enabled"])

    async def test_b1_b2_n2_cadence_prefetch_antirepeat_confirm_and_turn_notes_injection(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_cadence import (
            prefetch_core_reply_passive_cadence_io,
            prepare_core_reply_passive_cadence,
        )
        from astrbot_host.core_reply_outbound import (
            prepare_core_reply_outbound_message,
            record_same_target_reply_confirmed,
            same_target_reply_tracker,
        )
        from astrbot_host.core_reply_tools import inject_core_turn_notes

        same_target_reply_tracker().clear()
        ev = _FakeEvent(text="今天下班去哪", sender_id="u1", message_id="msg-antirep-1")
        ev.unified_msg_origin = "qq:group:g-antirep"
        prepared = {
            "channel": "group",
            "context": SimpleNamespace(key="grp-antirep", scope=SimpleNamespace(native_scope_id="g-antirep")),
            "group_scroll_key": "g-antirep",
            "event_id": "msg-antirep-1",
            "native_input": SimpleNamespace(event_id="msg-antirep-1", at=datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)),
            "outbound_settings": {**OUTBOUND_DEFAULTS, "same_target_antirepeat_enabled": True},
            "presentation_settings": {**GROUP_RHYTHM_DEFAULTS},
        }
        state = {"prepared": prepared}
        ev.set_extra(CORE_REPLY_CONTEXT_EXTRA, state)

        # B1: Pure read-only prefetch must never raise NameError or mutate state["_turn_notes"].
        with patch("astrbot_host.core_reply_cadence._read_cadence_settings_sync") as mock_cfg:
            mock_cfg.return_value = SimpleNamespace(
                enabled=False, engine="auto_jev", reply_length_preference="natural", opener_diversity_enabled=False,
            )
            pf_res = await prefetch_core_reply_passive_cadence_io(ev, req=None, application=None)
        self.assertIsInstance(pf_res, dict)
        self.assertEqual(pf_res["status"], "disabled")
        self.assertNotIn("_turn_notes", state)

        # N2: Preparing outbound message before send confirmation must NOT record into tracker yet.
        prepare_core_reply_outbound_message(ev, prepared, "第一句测试内容")
        self.assertEqual(same_target_reply_tracker().lookup("g-antirep", "msg-antirep-1"), "")

        # N2: Confirmed sends aggregate multiple bubbles for the same target.
        self.assertTrue(record_same_target_reply_confirmed(ev, "第一句测试内容"))
        self.assertTrue(record_same_target_reply_confirmed(ev, "第二句补充细节"))
        recorded = same_target_reply_tracker().lookup("g-antirep", "msg-antirep-1")
        self.assertIn("第一句测试内容", recorded)
        self.assertIn("第二句补充细节", recorded)

        # N2: When disabled, confirmed send does not record.
        ev_off = _FakeEvent(text="测试关闭", sender_id="u2", message_id="msg-antirep-off")
        ev_off.set_extra(CORE_REPLY_CONTEXT_EXTRA, {
            "prepared": {
                **prepared,
                "event_id": "msg-antirep-off",
                "outbound_settings": {**OUTBOUND_DEFAULTS, "same_target_antirepeat_enabled": False},
            }
        })
        self.assertFalse(record_same_target_reply_confirmed(ev_off, "不应该写入"))
        self.assertEqual(same_target_reply_tracker().lookup("g-antirep", "msg-antirep-off"), "")

        # B2: prepare_core_reply_passive_cadence -> inject_core_turn_notes injects cue into req.extra_user_content_parts.
        ev2 = _FakeEvent(text="补充问一下", sender_id="u1", message_id="msg-antirep-1")
        ev2.unified_msg_origin = "qq:group:g-antirep"
        state2 = {"prepared": prepared}
        ev2.set_extra(CORE_REPLY_CONTEXT_EXTRA, state2)
        await prepare_core_reply_passive_cadence(ev2, req=None, application=None, prefetched=pf_res)
        self.assertIn(SAME_TARGET_ANTIREPEAT_HEADER, state2["_turn_notes"].get("same_target_antirepeat", ""))
        self.assertIn("第一句测试内容", state2["_turn_notes"]["same_target_antirepeat"])
        self.assertIn("第二句补充细节", state2["_turn_notes"]["same_target_antirepeat"])

        req = SimpleNamespace(extra_user_content_parts=[])
        inject_core_turn_notes(ev2, req)
        injected_texts = [getattr(part, "text", str(part)) for part in req.extra_user_content_parts]
        self.assertTrue(
            any(SAME_TARGET_ANTIREPEAT_HEADER in txt and "第一句测试内容" in txt for txt in injected_texts),
            f"Expected same_target_antirepeat cue in extra_user_content_parts, got {injected_texts!r}",
        )

        # Disabled cleanup: clearing note removes the injected turn context part.
        state2["_turn_notes"]["same_target_antirepeat"] = ""
        inject_core_turn_notes(ev2, req)
        injected_after = [getattr(part, "text", str(part)) for part in req.extra_user_content_parts]
        self.assertFalse(any(SAME_TARGET_ANTIREPEAT_HEADER in txt for txt in injected_after))
        same_target_reply_tracker().clear()

    async def test_b3_freshness_gate_wires_real_classify_questions_without_patching_resolver(self):
        tracker = GroupScrollDistanceTracker()
        tracker.observe_message("grp-b3", message_id="m0", sender_id="u1", display_name="Alice", text="中午吃什么")
        tracker.observe_message("grp-b3", message_id="m1", sender_id="u2", display_name="Bob", text="刚发布新版本了")
        tracker.observe_message("grp-b3", message_id="m2", sender_id="u3", display_name="Cara", text="快去看更新说明")

        calls: list[dict] = []

        class _FakeDecisionService:
            async def classify_questions(self, state_json, questions, *, logical_source=None, **kwargs):
                calls.append({"state_json": state_json, "questions": questions, "logical_source": logical_source})
                return {
                    "status": "ok",
                    "answers": {
                        "still_fits": {
                            "choice": "stale",
                            "probabilities": {"fit": 0.08, "stale": 0.92},
                        }
                    },
                }

        fake_service = _FakeDecisionService()
        fake_app = SimpleNamespace(laya_decision_resolver=lambda ctx: fake_service)
        event = _FakeEvent(text="中午吃什么", sender_id="u1", message_id="m0")
        prepared = {
            "channel": "group",
            "context": SimpleNamespace(key="grp-b3", scope=SimpleNamespace(native_scope_id="grp-b3")),
            "group_scroll_key": "grp-b3",
            "text": "中午吃什么",
            "event_id": "m0",
            "group_inbound_seq": 1,
            "presentation_settings": {
                **GROUP_RHYTHM_DEFAULTS,
                "group_post_gen_freshness_gate_enabled": True,
            },
            "group_trigger": {"mentioned": False, "quoted_bot": False, "native_wakeup": False},
            "group_admission": {"reason": "natural_view"},
        }
        core = {
            "application": fake_app,
            "prepared": prepared,
            "_post_gen_elapsed_seconds": 20.0,
        }
        cancelled: list = []

        async def _fake_cancel(c):
            cancelled.append(c)

        with (
            patch("astrbot_host.core_reply_outbound.group_scroll_distance_tracker", return_value=tracker),
            patch("astrbot_host.core_reply_segmentation.cancel_core_voice_segment_prefetch", side_effect=_fake_cancel),
        ):
            keep = await run_post_gen_freshness_gate_for_event(event, "我也觉得拉面不错", core=core, prepared=prepared)

        self.assertFalse(keep)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["logical_source"], "post_gen_freshness_gate")
        self.assertIn("still_fits", calls[0]["questions"])
        self.assertTrue(core.get("silent_suppressed"))
        self.assertEqual(len(cancelled), 1)

    def test_b4_inflight_burst_reads_real_reply_settings_and_merges_attachments(self):
        from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
        from astrbot_host.core_reply_steering import (
            apply_steered_merged_attachments_to_event,
            extract_steering_attachments,
        )
        from astrbot_host.multi_session import MultiHostSession
        from companion_v2.conversation.reply_settings import GROUP as RS_GROUP

        now = [200.0]
        coordinator = PreFirstTokenSteeringCoordinator(clock=lambda: now[0])

        class _TempFileEvent(_FakeEvent):
            def __init__(self, **kwargs):
                super().__init__(**kwargs)
                self._temporary_local_files: set[str] = set()

            def track_temporary_local_file(self, path: str):
                self._temporary_local_files.add(path)

            def untrack_temporary_local_file(self, path: str):
                self._temporary_local_files.discard(path)

        img1 = SimpleNamespace(type="Image", file="/tmp/steering_img_1.png")
        img2 = SimpleNamespace(type="Image", file="/tmp/steering_img_2.png")
        ev1 = _TempFileEvent(text="帮我看下这张", sender_id="user_a", message_id="m1", parts=(img1,))
        ev1.track_temporary_local_file("/tmp/steering_img_1.png")
        ev1.set_extra(CORE_REPLY_CONTEXT_EXTRA, {})

        handle = coordinator.begin_turn(
            "group:g-burst",
            turn_id="t-burst",
            channel="group",
            speaker_id="user_a",
            initial_text="帮我看下这张",
            event=ev1,
            event_id="m1",
            initial_attachments=extract_steering_attachments(ev1),
        )

        snapshot = SimpleNamespace(
            values={
                f"{RS_GROUP}.inflight_same_sender_burst_merge_enabled": True,
                f"{RS_GROUP}.inflight_same_sender_burst_window_seconds": 10,
            }
        )
        session = MultiHostSession.__new__(MultiHostSession)
        session.reply_steering = coordinator
        session.now = lambda: datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc)
        session.application = SimpleNamespace(
            reply_settings=SimpleNamespace(snapshot=lambda actor, ctx, at: snapshot),
            _core_reply_tool_executor=None,
        )

        now[0] = 205.0
        ev2 = _TempFileEvent(text="还有第二张", sender_id="user_a", message_id="m2", parts=(img2,))
        ev2.track_temporary_local_file("/tmp/steering_img_2.png")
        ctx = SimpleNamespace(actor="actor-a", key="group:g-burst", scope=SimpleNamespace(key="group:g-burst"))
        dec = session.try_steer_inflight_turn(
            ev2,
            context=ctx,
            session_key="group:g-burst",
            speaker_id="user_a",
            text="还有第二张",
            event_id="m2",
            channel="group",
        )
        self.assertTrue(dec.interrupted)
        self.assertEqual(len(handle.merged_attachments), 2)
        self.assertEqual(len(ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA).get("_steering_merged_attachments") or ()), 1)

        # Rerun receives ev2 and cleanly transfers img1 + drains _steering_merged_attachments
        rerun = coordinator.begin_rerun(handle, event=ev2, event_id="m2")
        added = apply_steered_merged_attachments_to_event(
            ev2,
            rerun.merged_attachments,
            source_events=rerun.merged_attachment_sources,
        )
        self.assertEqual(len(added), 1)
        self.assertIs(added[0], img1)
        self.assertIn(img1, ev2.message_obj.message)
        self.assertIn(img2, ev2.message_obj.message)
        self.assertIn("/tmp/steering_img_1.png", ev2._temporary_local_files)
        self.assertNotIn("/tmp/steering_img_1.png", ev1._temporary_local_files)
        self.assertNotIn("_steering_merged_attachments", ev1.get_extra(CORE_REPLY_CONTEXT_EXTRA))

    async def test_b5_n1_n3_reply_now_contract_falsy_zero_and_explicit_policy(self):
        from astrbot_host.core_reply_decision import prepare_core_reply_decision
        from astrbot_host.laya_client import _decision_from_result
        from companion_v2.conversation.participation import GroupParticipation
        from companion_v2.decision.contract import DECISION_FIELDS, parse_decision

        base_doc = {
            "turn_state": "complete",
            "action": "interject",
            "reply_intent": "acknowledge",
            "reply_style": "brief",
            "reply_form": "text",
            "segment_mode": "single",
            "tool_need": "none",
            "reason_codes": [],
        }
        # Contract remains 8-field when reply_now is absent
        base_dec = parse_decision(base_doc)
        self.assertEqual(set(base_dec.document().keys()), set(DECISION_FIELDS))

        # _decision_from_result extracts reply_now + calibrated probability mass
        parsed = _decision_from_result(
            {
                "answers": {
                    "turn_state": {"type": "choice", "choice": "complete"},
                    "action": {"type": "choice", "choice": "interject", "answer_confidence": 0.8},
                    "reply_intent": {"type": "choice", "choice": "acknowledge"},
                    "reply_style": {"type": "choice", "choice": "brief"},
                    "reply_form": {"type": "choice", "choice": "text"},
                    "segment_mode": {"type": "choice", "choice": "single"},
                    "tool_need": {"type": "choice", "choice": "none"},
                    "reply_now": {
                        "type": "choice",
                        "choice": "reply_now",
                        "probabilities": {"reply_now": 0.72, "stay_silent": 0.28},
                    },
                }
            }
        )
        self.assertEqual(parsed.document()["reply_now"], "reply_now")
        self.assertAlmostEqual(parsed.reply_now_confidence, 0.72, places=3)

        # Standalone fallback via classify_questions + falsy zero min_interval_minutes=0 / max_daily=0
        at = datetime(2026, 5, 1, 12, 0, tzinfo=timezone.utc)
        classify_calls: list[str] = []

        class _FakeLayaService:
            async def decide(self, _facts):
                return {"status": "ok", "decision": dict(base_doc), "mode": "test", "elapsed_ms": 1, "enabled_fields": {"action": True}}

            async def classify_questions(self, state_json, questions, *, logical_source=None, **kwargs):
                classify_calls.append(str(logical_source or ""))
                return {
                    "status": "ok",
                    "answers": {
                        "reply_now": {
                            "choice": "reply_now",
                            "probabilities": {"reply_now": 0.85, "stay_silent": 0.15},
                        }
                    },
                }

        fake_app = SimpleNamespace(laya_decision_resolver=lambda ctx: _FakeLayaService())
        ev_zero_cd = _FakeEvent(text="今天好热闹", sender_id="u1", message_id="m-z1")
        prepared_zero_cd = {
            "channel": "group",
            "event_id": "m-z1",
            "turn_id": "t-z1",
            "text": "今天好热闹",
            "native_input": SimpleNamespace(
                event_id="m-z1",
                text="今天好热闹",
                at=at,
                principal=SimpleNamespace(native_account_id="u1"),
            ),
            "context": SimpleNamespace(
                key="grp-z",
                scope=SimpleNamespace(account_id="bot1"),
                role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="r1")),
            ),
            "group_trigger": {
                "mentioned": False,
                "quoted_bot": False,
                "native_wakeup": False,
                "mentions_others": False,
                "has_image": False,
            },
            "group_admission": {
                "reason": "interjection",
                "participation_policy": {
                    "dynamic_decay_enabled": True,
                    "style_preset": "tsundere_restrained",
                    "min_interval_minutes": 0,  # explicit 0 = no cooldown
                    "max_daily": 10,
                    "used_today": 0,
                    "recent_acts": [(at - timedelta(seconds=5)).isoformat()],
                    "reply_now_threshold": 0.62,
                },
            },
        }
        res_zero_cd = await prepare_core_reply_decision(ev_zero_cd, prepared_zero_cd, application=fake_app, now=lambda: at)
        self.assertEqual(classify_calls, ["group_reply_now"])
        self.assertTrue(res_zero_cd["reply_now_naturalness"]["allow"])
        self.assertEqual(res_zero_cd["reply_now_naturalness"]["gate"]["effective_cooldown_seconds"], 0.0)
        # tsundere_restrained recent_threshold_step=0.07 -> 0.62 + 0.07*1 = 0.69
        self.assertAlmostEqual(
            res_zero_cd["reply_now_naturalness"]["gate"]["effective_reply_now_threshold"], 0.69, places=4
        )

        # Explicit max_daily=0 must disable interjection instead of turning into 10/day
        prepared_zero_cap = {
            **prepared_zero_cd,
            "group_admission": {
                "reason": "interjection",
                "participation_policy": {
                    "dynamic_decay_enabled": True,
                    "style_preset": "tsundere_restrained",
                    "min_interval_minutes": 0,
                    "max_daily": 0,
                    "used_today": 0,
                    "recent_acts": (),
                    "reply_now_threshold": 0.62,
                },
            },
        }
        res_zero_cap = await prepare_core_reply_decision(ev_zero_cd, prepared_zero_cap, application=fake_app, now=lambda: at)
        self.assertFalse(res_zero_cap["reply_now_naturalness"]["allow"])
        self.assertEqual(res_zero_cap["reply_now_naturalness"]["reason"], "daily_cap_disabled")
        self.assertEqual(res_zero_cap["reply_now_naturalness"]["gate"]["soft_daily_cap"], 0)
        self.assertTrue(res_zero_cap["suppress_reply"])

        # N3: explicit_fields lets users explicitly retain 180 / 2 / dynamic=False on non-classic presets
        pol_explicit = GroupParticipation._interjection_policy(
            {
                **GROUP_PARTICIPATION_DEFAULTS,
                "enable_group_interjection": True,
                "group_interject_style_preset": "tsundere_restrained",
                "group_interject_min_interval_minutes": 180,
                "group_interject_max_daily": 2,
                "group_interject_dynamic_decay_enabled": False,
            },
            {},
            explicit_fields=frozenset({
                "group_interject_style_preset",
                "group_interject_min_interval_minutes",
                "group_interject_max_daily",
                "group_interject_dynamic_decay_enabled",
            }),
        )
        self.assertEqual(pol_explicit.min_interval_seconds, 180 * 60)
        self.assertEqual(pol_explicit.max_daily, 2)
        self.assertFalse(pol_explicit.dynamic_decay_enabled)

    def test_b6_text_after_pure_sticker_clears_settle_deadline(self):
        now = [100.0]
        policy = DebouncePolicy(enabled=True, min_seconds=3.0, max_seconds=5.0, total_seconds=12.0)
        debounce = PrivateDebounce(policy=policy, clock=lambda: now[0], log_enabled=False)

        ev_text1 = _FakeEvent(text="先说第一句", message_id="m1")
        r1 = debounce.reserve("u-b6", ev_text1, "先说第一句", received_at=100.0, policy_override=policy)
        old_deadline = r1.pending.latest_received + debounce._quiet_for(r1.pending)

        now[0] = 101.5
        sticker_part = SimpleNamespace(type="Image", subType=1, summary="[动画表情]", file="stk.gif")
        ev_stk = _FakeEvent(text="", message_id="m2", parts=(sticker_part,))
        r2 = debounce.reserve("u-b6", ev_stk, "", received_at=101.5, attachments=(sticker_part,))
        self.assertIsNotNone(r2.pending.settle_deadline)
        self.assertLessEqual(r2.pending.settle_deadline, old_deadline)

        # Follow-up real text arrives BEFORE old_deadline -> must clear sticker settle_deadline
        now[0] = 102.0
        ev_text2 = _FakeEvent(text="等等我再补充一点细节", message_id="m3")
        r3 = debounce.reserve("u-b6", ev_text2, "等等我再补充一点细节", received_at=102.0)
        self.assertIsNotNone(r3)
        self.assertFalse(r3.pending.expired_ready)
        self.assertIsNone(r3.pending.settle_deadline)
        self.assertEqual(r3.pending.latest_received, 102.0)

    def test_b8_frontend_backend_reply_now_and_preset_interval_parity(self):
        laya_js = (REPO_ROOT / "pages/陪伴小屋/laya-control-center.js").read_text(encoding="utf-8")
        exp_js = (REPO_ROOT / "pages/陪伴小屋/experience-presets.js").read_text(encoding="utf-8")
        self.assertIn("reply_now:", laya_js)
        self.assertIn("stay_silent:", laya_js)
        self.assertNotIn('yes: "自然合适（此刻接话）"', laya_js)
        self.assertIn("8 分钟基准冷却", laya_js)
        self.assertIn("3 分钟基准冷却", laya_js)
        self.assertIn("8分钟动态衰减", exp_js)
        self.assertIn("3分钟动态衰减", exp_js)


if __name__ == "__main__":
    unittest.main()
