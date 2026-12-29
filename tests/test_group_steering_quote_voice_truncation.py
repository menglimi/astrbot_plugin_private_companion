"""Regression tests for voice comfort gate, speaker-isolated group steering,
cross-speaker forced quoting, streaming truncation guards, and light/heavy group queues.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace as NS
import unittest

from tests import astrbot_data_root  # noqa: F401 - isolate AstrBot SDK paths before host imports

from astrbot.core.message.components import Plain, Reply
from astrbot.core.message.message_event_result import MessageChain

from astrbot_host.core_reply_followup_guard import CoreReplyFollowUpGuard, mark_active_turn_heavy
from astrbot_host.core_reply_outbound import (
    GROUP_INBOUND_SEQ_EXTRA,
    GROUP_SCROLL_KEY_EXTRA,
    GroupScrollDistanceTracker,
    group_scroll_distance_tracker,
    prepare_core_reply_outbound_message,
    should_force_clarity_group_quote,
)
from astrbot_host.core_reply_segmentation import _StreamingVoiceProtocolFilter
from astrbot_host.core_reply_steering import (
    PreFirstTokenSteeringCoordinator,
    SteeringBlockReason,
)
from companion_v2.adapters.astrbot.native import NativeConversationInput
from companion_v2.conversation.multimodal_gate import (
    detect_suppressor_signals,
    evaluate_sticker_turn_gate,
    evaluate_voice_delivery_gate,
    evaluate_voice_turn_gate,
)
from companion_v2.conversation.voice_reply import VoiceReplyPolicy
from companion_v2.decision.turn_intent_bundle import parse_turn_intent_bundle


def _stub_group_event(*, umo="qq:GroupMessage:g-9", sender_id="u-a", message_id="m-1", text="hi", components=None):
    extras = {}
    ev = NS(
        unified_msg_origin=umo,
        session_id=umo,
        message_str=text,
        _stopped=False,
        message_obj=NS(
            type=NS(value="GroupMessage"),
            message=list(components) if components is not None else [Plain(text=text)],
            message_id=message_id,
            message_str=text,
            sender=NS(user_id=sender_id),
        ),
        get_sender_id=lambda: sender_id,
        get_messages=lambda: ev.message_obj.message,
        get_message_str=lambda: ev.message_str,
        get_extra=lambda k, default=None: extras.get(k, default),
        set_extra=lambda k, v: extras.__setitem__(k, v),
        is_stopped=lambda: ev._stopped,
        _extras=extras,
    )
    return ev


class VoiceComfortAndConflictGateTests(unittest.TestCase):
    def test_distressed_and_serious_turns_allow_voice_while_hostile_and_crisis_mute_voice(self):
        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")
        distressed = parse_turn_intent_bundle({"turn_posture": "distressed"})
        serious = parse_turn_intent_bundle({"turn_posture": "serious"})
        hostile = parse_turn_intent_bundle({"turn_posture": "hostile"})

        # Distressed comfort turn -> voice allowed, playful sticker still suppressed!
        v_distressed = evaluate_voice_turn_gate(
            user_text="今天好难过，想听你说说话",
            policy=policy,
            turn_intent_bundle=distressed,
            engine="auto_jev",
        )
        self.assertTrue(v_distressed.allow)
        vd_distressed = evaluate_voice_delivery_gate(
            user_text="今天好难过",
            reply_text="别难过，我一直都在陪着你。",
            policy=policy,
            turn_intent_bundle=distressed,
            engine="auto_jev",
        )
        self.assertTrue(vd_distressed.allow)
        s_distressed = evaluate_sticker_turn_gate(
            user_text="今天好难过",
            turn_intent_bundle=distressed,
            engine="auto_jev",
        )
        self.assertFalse(s_distressed.allow)
        self.assertEqual(s_distressed.reason, "serious_conflict")

        # Serious heart-to-heart turn + Laya reply_style=serious -> voice still allowed!
        v_serious = evaluate_voice_turn_gate(
            user_text="我想认真跟你聊聊这件事",
            policy=policy,
            laya_decision={"status": "ok", "applied_decision": {"reply_style": "serious"}},
            turn_intent_bundle=serious,
            engine="auto_jev",
        )
        self.assertTrue(v_serious.allow)
        vd_serious = evaluate_voice_delivery_gate(
            user_text="我想认真跟你聊聊",
            reply_text="好，我认真听你说。",
            policy=policy,
            laya_decision={"status": "ok", "applied_decision": {"reply_style": "serious"}},
            turn_intent_bundle=serious,
            engine="auto_jev",
        )
        self.assertTrue(vd_serious.allow)

        # Hostile turn -> voice STILL hard-muted unless explicitly requested!
        v_hostile = evaluate_voice_turn_gate(
            user_text="滚开别烦我",
            policy=policy,
            turn_intent_bundle=hostile,
            engine="auto_jev",
        )
        self.assertFalse(v_hostile.allow)
        self.assertEqual(v_hostile.reason, "serious_conflict")

        # Explicit voice request overrides even hostile posture.
        explicit_hostile = parse_turn_intent_bundle({"turn_posture": "hostile", "media_request": "voice"})
        v_explicit = evaluate_voice_turn_gate(
            user_text="你用语音说清楚",
            policy=policy,
            turn_intent_bundle=explicit_hostile,
            engine="auto_jev",
        )
        self.assertTrue(v_explicit.allow)
        self.assertEqual(v_explicit.tier, "explicit_override")

        # Direct modality="voice" vs default modality="all"
        self.assertEqual(detect_suppressor_signals(turn_intent_bundle=distressed, modality="voice"), ())
        self.assertIn("serious_conflict", detect_suppressor_signals(turn_intent_bundle=distressed))
        self.assertIn("serious_conflict", detect_suppressor_signals(turn_intent_bundle=hostile, modality="voice"))


class GroupSteeringIsolationAndAnchorTests(unittest.TestCase):
    def test_cross_speaker_mention_never_hijacks_and_same_speaker_preserves_anchor_and_mention(self):
        coordinator = PreFirstTokenSteeringCoordinator()
        handle = coordinator.begin_turn(
            "scope:group:100",
            turn_id="turn-a",
            channel="group",
            speaker_id="alice",
            initial_text="@冬马 今天晚上有空吗",
            event_id="msg-a-1",
            initial_mentioned=True,
            primary_quote_anchor_id="msg-a-1",
        )

        # Speaker B mentioning @bot must NEVER interrupt Speaker A.
        bob = coordinator.try_interrupt(
            "scope:group:100",
            sender_id="bob",
            text="@冬马 帮我画张图",
            event_id="msg-b-1",
            explicit_mention_bot=True,
        )
        self.assertFalse(bob.interrupted)
        self.assertEqual(bob.block_reason, SteeringBlockReason.UNRELATED_SENDER)
        self.assertTrue(bob.defer_to_next_turn)
        self.assertFalse(handle.abort_signal.aborted)

        # Speaker A sending a follow-up cleanly interrupts and preserves anchor + mention across rerun.
        alice2 = coordinator.try_interrupt(
            "scope:group:100",
            sender_id="alice",
            text="想去吃拉面",
            event_id="msg-a-2",
            explicit_mention_bot=False,
        )
        self.assertTrue(alice2.interrupted)
        pending = coordinator.consume_pending_rerun("scope:group:100", event_id="msg-a-2")
        self.assertIsNotNone(pending)
        rerun = coordinator.begin_rerun(pending, event_id="msg-a-2")
        self.assertTrue(rerun.initial_mentioned)
        self.assertEqual(rerun.primary_quote_anchor_id, "msg-a-1")
        self.assertEqual(rerun.merged_text, "@冬马 今天晚上有空吗\n想去吃拉面")


class CrossSpeakerForcedGroupQuoteTests(unittest.TestCase):
    def setUp(self):
        group_scroll_distance_tracker().clear()

    def tearDown(self):
        group_scroll_distance_tracker().clear()

    def test_tracker_detects_single_intervening_other_speaker_and_forces_first_bubble_quote(self):
        tracker = GroupScrollDistanceTracker()
        seq_a = tracker.observe_message("g-1", sender_id="alice", is_bot=False)
        # Same speaker follow-up does NOT count as another speaker intervening.
        tracker.observe_message("g-1", sender_id="alice", is_bot=False)
        self.assertFalse(tracker.has_intervening_other_speaker("g-1", inbound_seq=seq_a, target_sender_id="alice"))
        # Bot's own message does NOT count as another human speaker.
        tracker.observe_message("g-1", sender_id="bot", is_bot=True)
        self.assertFalse(tracker.has_intervening_other_speaker("g-1", inbound_seq=seq_a, target_sender_id="alice"))
        # Single message from Bob -> immediately True!
        tracker.observe_message("g-1", sender_id="bob", is_bot=False)
        self.assertTrue(tracker.has_intervening_other_speaker("g-1", inbound_seq=seq_a, target_sender_id="alice"))
        self.assertTrue(
            should_force_clarity_group_quote(
                target_distance=1,
                target_elapsed_seconds=1.0,
                is_multitarget_route=False,
                intervening_other_speaker=True,
            )
        )

    def test_outbound_forces_reply_when_other_speaker_intervened_even_at_distance_one(self):
        tracker = group_scroll_distance_tracker()
        seq_a = tracker.observe_message("g-key", sender_id="alice", is_bot=False)
        tracker.observe_message("g-key", sender_id="bob", is_bot=False)

        ev = _stub_group_event(umo="g-key", sender_id="alice", message_id="msg-a-1", text="帮我看下")
        ev.set_extra(GROUP_SCROLL_KEY_EXTRA, "g-key")
        ev.set_extra(GROUP_INBOUND_SEQ_EXTRA, seq_a)
        ev.set_extra("_companion_v2_core_reply_context", {"outbound_first_text_segment": 0})
        prepared = {
            "channel": "group",
            "event_id": "msg-a-1",
            "group_scroll_key": "g-key",
            "group_inbound_seq": seq_a,
            "native_input": NativeConversationInput(
                "msg-a-1", NS(native_account_id="alice"), None, None, "帮我看下", None, None, "",
            ),
            # Probabilistic/auto policy with high distance threshold so ONLY intervening_other_speaker fires.
            "outbound_settings": {
                "group_auto_quote_policy": "auto",
                "group_auto_quote_distance_threshold": 10,
                "group_auto_quote_elapsed_seconds": 300,
            },
        }
        out = prepare_core_reply_outbound_message(ev, prepared, MessageChain(chain=[Plain("我看完啦。")]))
        self.assertIsInstance(out.chain[0], Reply)
        self.assertEqual(out.chain[0].id, "msg-a-1")

        # Explicit group_auto_quote_policy="never" still respects opt-out.
        prepared_never = {
            **prepared,
            "outbound_settings": {**prepared["outbound_settings"], "group_auto_quote_policy": "never"},
        }
        out_never = prepare_core_reply_outbound_message(ev, prepared_never, MessageChain(chain=[Plain("我看完啦。")]))
        self.assertFalse(any(isinstance(part, Reply) for part in out_never.chain))

    def test_steering_rerun_preserves_primary_quote_anchor(self):
        ev = _stub_group_event(umo="g-steer", sender_id="alice", message_id="msg-a-2", text="加冰")
        ev.set_extra("_companion_v2_core_reply_context", {"outbound_first_text_segment": 0})
        prepared = {
            "channel": "group",
            "event_id": "msg-a-2",
            "steering_rerun": True,
            "steering_quote_anchor_id": "msg-a-1",
            "intervening_other_speaker": True,
            "native_input": NativeConversationInput(
                "msg-a-2", NS(native_account_id="alice"), None, None, "加冰", None, None, "",
            ),
            "outbound_settings": {"group_auto_quote_policy": "auto"},
        }
        out = prepare_core_reply_outbound_message(ev, prepared, MessageChain(chain=[Plain("好，记下了。")]))
        self.assertIsInstance(out.chain[0], Reply)
        self.assertEqual(out.chain[0].id, "msg-a-1")


class StreamingTruncationAndBilingualGuardTests(unittest.TestCase):
    def test_closed_short_voice_without_translation_preserves_voice_span_without_leaking_foreign_text(self):
        policy = VoiceReplyPolicy(generation_mode="model_tag", language="ja", foreign_text_mode="translation")
        filt = _StreamingVoiceProtocolFilter(policy)
        visible = filt.feed('<pc_tts lang="ja">おかえり</pc_tts>') + filt.finish()
        self.assertEqual(visible, "")
        self.assertEqual(len(filt.voice_spans()), 1)
        self.assertIn("おかえり", filt.voice_spans()[0][1])

    def test_unclosed_japanese_voice_tag_at_eof_does_not_leak_half_japanese_fragment(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        filt = _StreamingVoiceProtocolFilter(policy)
        chunks = [
            filt.feed("<pc_tts lang=\"ja\">[照れを隠して小声で]もう、確認は"),
            filt.finish(),
        ]
        visible = "".join(chunks)
        self.assertEqual(visible, "")
        self.assertEqual(filt.voice_spans(), ())

    def test_complete_bilingual_turn_followed_by_truncated_tail_keeps_clean_chinese_only(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        filt = _StreamingVoiceProtocolFilter(policy)
        emitted = [
            filt.feed("<pc_tts lang=\"ja\">[優しく]おかえり。</pc_tts>欢迎回来。"),
            filt.feed("<pc_tts lang=\"ja\">[照れを隠して小声で]もう、確認は"),
            filt.finish(),
        ]
        visible = "".join(emitted)
        self.assertEqual(visible, "欢迎回来。")
        self.assertEqual(len(filt.voice_spans()), 1)

    def test_unclosed_control_tag_and_drama_cue_tail_stripped_at_eof(self):
        policy = VoiceReplyPolicy(
            generation_mode="model_tag",
            language="ja",
            foreign_text_mode="translation",
        )
        filt = _StreamingVoiceProtocolFilter(policy)
        visible = filt.feed("好的我知道了。[照れを隠して") + filt.finish()
        self.assertEqual(visible, "好的我知道了。")

        filt2 = _StreamingVoiceProtocolFilter(policy)
        visible2 = filt2.feed("没问题。<pc_meta role=\"x") + filt2.finish()
        self.assertEqual(visible2, "没问题。")


class LightVsHeavyGroupQueueDecouplingTests(unittest.IsolatedAsyncioTestCase):
    async def test_heavy_image_gen_turn_releases_other_speakers_casual_chat_immediately(self):
        guard = CoreReplyFollowUpGuard(
            wait_timeout_seconds=180.0,
            active_runners_getter=lambda: {},
            host_serializes_media=False,
        )
        umo = "qq:GroupMessage:heavy-test"
        ev_a = _stub_group_event(umo=umo, sender_id="alice", message_id="m-a", text="画一张雪景图")
        ev_b1 = _stub_group_event(umo=umo, sender_id="bob", message_id="m-b1", text="大家晚饭吃什么")
        ev_b2 = _stub_group_event(umo=umo, sender_id="charlie", message_id="m-c1", text="我刚到家")
        a_started = asyncio.Event()
        a_release = asyncio.Event()

        async def run_alice_heavy():
            out = await guard.enter(ev_a, event_ref="m-a", channel="group")
            self.assertEqual(out["reason"], "immediate")
            a_started.set()
            await a_release.wait()
            guard.finish_turn(ev_a)

        task_a = asyncio.create_task(run_alice_heavy())
        await a_started.wait()

        # Bob arrives BEFORE Alice enters heavy image-gen -> Bob queues briefly.
        task_b1 = asyncio.create_task(guard.enter(ev_b1, event_ref="m-b1", channel="group"))
        await asyncio.sleep(0.02)
        self.assertFalse(task_b1.done())

        # Alice invokes image.generate -> mark_active_turn_heavy releases Bob immediately!
        self.assertTrue(mark_active_turn_heavy(ev_a, reason="image.generate"))
        out_b1 = await asyncio.wait_for(task_b1, timeout=0.5)
        self.assertEqual(out_b1["reason"], "heavy_lane_bypass")
        guard.finish_turn(ev_b1)

        # Charlie arrives while Alice's heavy image-gen is STILL running -> bypasses immediately!
        out_c1 = await asyncio.wait_for(
            guard.enter(ev_b2, event_ref="m-c1", channel="group"),
            timeout=0.5,
        )
        self.assertFalse(out_c1["waited"])
        self.assertEqual(out_c1["reason"], "heavy_lane_bypass")
        guard.finish_turn(ev_b2)

        a_release.set()
        await asyncio.wait_for(task_a, timeout=0.5)
        self.assertEqual(guard._keys, {})


if __name__ == "__main__":
    unittest.main()
