"""Tests for the 5-Pillar ASMR-friendly progressive long-voice streaming and OneBot bridge architecture."""

from __future__ import annotations

import asyncio
import base64
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock

from astrbot.core.message.components import Plain, Record, Reply

from astrbot_host.core_reply import (
    CORE_REPLY_CONTEXT_EXTRA,
    group_chat_activity_seq,
    prepare_core_reply_event,
    record_group_chat_activity,
)
from astrbot_host.core_reply_voice import (
    iter_synthesized_chunks_ordered,
    resolve_voice_intent_tier,
)
from companion_v2.conversation.voice_reply import (
    VoiceIntentTier,
    VoiceReplyPolicy,
    classify_voice_intent_tier,
    progressive_speech_chunks,
)
from companion_v2.decision.turn_intent_bundle import (
    _CORE_QUESTIONS,
    parse_turn_intent_bundle,
)
from companion_v2.foundation.outcome import Outcome
from tests.test_astrbot_core_reply import FakeEvent


async def _allow(_prepared):
    return Outcome.success(True)


def _fake_audio(tag: str) -> dict:
    payload = base64.b64encode(tag.encode("utf-8")).decode("ascii")
    return {"type": "record", "data": {"file": f"base64://{payload}"}}


def _make_long_asmr_text() -> str:
    sentences = [
        f"第{i}段轻声耳语，呼吸慢慢放轻，闭上眼睛安心睡吧，不用想别的事情。"
        for i in range(1, 32)
    ]
    return "".join(sentences)


class VoiceIntentAndChunkingTests(unittest.TestCase):
    def test_laya_media_request_voice_criteria_explicitly_covers_asmr(self):
        criteria = _CORE_QUESTIONS["media_request"]["criteria"]["voice"]
        self.assertIn("ASMR", criteria)
        self.assertIn("耳语", criteria)
        self.assertIn("哄睡", criteria)

    def test_two_tier_voice_intent_classification_zero_wordlists(self):
        voice_bundle = parse_turn_intent_bundle(
            {"media_request": "voice", "turn_posture": "playful", "turn_tone": "warm", "memory_recall_need": "none"},
        )
        none_bundle = parse_turn_intent_bundle(
            {"media_request": "none", "turn_posture": "casual", "turn_tone": "neutral", "memory_recall_need": "none"},
        )
        always_policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")

        self.assertIs(
            classify_voice_intent_tier(turn_intent_bundle=voice_bundle, policy=always_policy),
            VoiceIntentTier.EXPLICIT,
        )
        self.assertIs(
            classify_voice_intent_tier(
                turn_intent_bundle=none_bundle,
                speech='<whisper>おやすみ、ゆっくり寝てね</whisper>',
                policy=always_policy,
            ),
            VoiceIntentTier.EXPLICIT,
        )
        self.assertIs(
            classify_voice_intent_tier(
                turn_intent_bundle=none_bundle,
                speech="今天天气还不错。",
                policy=always_policy,
            ),
            VoiceIntentTier.AMBIENT,
        )
        self.assertIs(
            resolve_voice_intent_tier({"laya_turn_bundle": voice_bundle, "voice_reply_policy": always_policy}),
            VoiceIntentTier.EXPLICIT,
        )

    def test_progressive_head_start_chunking_makes_clip_one_fast_and_preserves_full_text(self):
        long_text = _make_long_asmr_text()
        self.assertGreater(len(long_text), 800)
        chunks = progressive_speech_chunks(long_text, maximum=360, head_start_threshold=300, first_chunk_max=180)
        self.assertGreaterEqual(len(chunks), 3)
        self.assertLessEqual(len(chunks[0]), 200)
        self.assertGreaterEqual(len(chunks[0]), 120)
        # Subsequent chunks preserve normal immersive chunk size.
        self.assertGreater(len(chunks[1]), len(chunks[0]))
        self.assertEqual("".join(chunks), long_text)

        # Short utterances (<=300 chars) are untouched.
        short_text = "晚安，早点休息呀。" * 6
        self.assertEqual(
            progressive_speech_chunks(short_text, maximum=360, head_start_threshold=300, first_chunk_max=180),
            (short_text,),
        )

    def test_prompt_level_authoring_guidance_differentiates_essays_vs_explicit_asmr(self):
        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag")
        instr = policy.instruction
        self.assertIn("ASMR", instr)
        self.assertIn("豁免逐段全量朗读", instr)
        self.assertIn("不必机械逐字通读整篇长文", instr)
        self.assertIn("绝不敷衍缩写", instr)


class ProgressiveStreamingBridgeAndPresenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_iter_synthesized_chunks_ordered_yields_clip1_early_and_preserves_strict_order(self):
        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", segment_mode="whole")
        delays = [0.03, 0.14, 0.02, 0.28]

        async def fake_renderer(_ctx, chunk, *, chunk_index=0, **_kwargs):
            await asyncio.sleep(delays[chunk_index])
            return _fake_audio(f"clip-{chunk_index}:{chunk}")

        started = time.monotonic()
        received: list[tuple[int, float, str]] = []
        report: dict = {}
        async for idx, total, records, _lang in iter_synthesized_chunks_ordered(
            NS(get_extra=lambda *_a, **_kw: None),
            NS(),
            ["c0", "c1", "c2", "c3"],
            policy,
            kind="private",
            singing=False,
            renderer=fake_renderer,
            segment_index=0,
            segment_count=1,
            whole=True,
            report=report,
        ):
            received.append((idx, time.monotonic() - started, records[0].text))
            self.assertEqual(total, 4)

        self.assertEqual([item[0] for item in received], [0, 1, 2, 3])
        # Clip 0 arrives well before clip 3 completes (at least 50% earlier than gather barrier).
        first_elapsed = received[0][1]
        last_elapsed = received[-1][1]
        self.assertLess(first_elapsed, last_elapsed * 0.5)
        self.assertEqual(report["succeeded"], 4)
        self.assertEqual(report["failed"], 0)

    async def test_per_session_fifo_voice_queue_prevents_cross_turn_interleaving(self):
        policy = VoiceReplyPolicy(
            trigger_mode="always",
            generation_mode="model_tag",
            segment_mode="whole",
            max_speech_chars=300,
        )
        session_umo = "onebot:GroupMessage:fifo-test-9001"
        sent_order: list[str] = []

        def make_event(tag: str):
            ev = FakeEvent()
            ev.get_platform_name = lambda: "aiocqhttp"
            ev.unified_msg_origin = session_umo

            async def record_send(chain, *_a, **_kw):
                for comp in getattr(chain, "chain", ()):
                    if isinstance(comp, Record):
                        sent_order.append(f"{tag}:{comp.text[:8]}")
                return {"message_id": f"m-{tag}-{len(sent_order)}"}

            ev.send = record_send
            return ev

        ev_a = make_event("A")
        ev_b = make_event("B")
        prep_a = {
            "channel": "group",
            "event_id": "msg-a",
            "event_ref": "ref-a",
            "voice_reply_policy": policy,
            "context": NS(scope=NS(kind=NS(value="group"))),
            "native_input": NS(text="A"),
        }
        prep_b = {
            "channel": "group",
            "event_id": "msg-b",
            "event_ref": "ref-b",
            "voice_reply_policy": policy,
            "context": NS(scope=NS(kind=NS(value="group"))),
            "native_input": NS(text="B"),
        }
        prepare_core_reply_event(ev_a, prep_a, authorize=_allow)
        prepare_core_reply_event(ev_b, prep_b, authorize=_allow)
        core_a = ev_a.get_extra(CORE_REPLY_CONTEXT_EXTRA)
        core_b = ev_b.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def slow_a(_ctx, chunk, **_kw):
            await asyncio.sleep(0.03)
            return _fake_audio(chunk)

        async def fast_b(_ctx, chunk, **_kw):
            await asyncio.sleep(0.005)
            return _fake_audio(chunk)

        long_a = _make_long_asmr_text()
        short_b = "收到啦，马上来看。"

        # Dispatch Turn A (multi-chunk) and immediately Turn B (fast single-chunk).
        from unittest.mock import patch
        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task_a = core_a["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": long_a, "spans": ((0, long_a),), "renderer": slow_a},
            )
            task_b = core_b["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": short_b, "spans": ((0, short_b),), "renderer": fast_b},
            )
            await asyncio.wait_for(asyncio.gather(task_a, task_b), 5.0)

        a_indices = [i for i, item in enumerate(sent_order) if item.startswith("A:")]
        b_indices = [i for i, item in enumerate(sent_order) if item.startswith("B:")]
        self.assertGreaterEqual(len(a_indices), 3)
        self.assertEqual(len(b_indices), 1)
        # All of Turn A's clips strictly precede Turn B's clips — zero interleaving!
        self.assertLess(max(a_indices), min(b_indices))

    async def test_group_drift_bridge_triggers_only_when_two_or_more_intervening_messages(self):
        from unittest.mock import patch

        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", segment_mode="whole")

        async def run_case(*, channel: str, intervening_count: int, umo: str):
            ev = FakeEvent()
            ev.get_platform_name = lambda: "aiocqhttp"
            ev.unified_msg_origin = umo
            sent_chains: list[list] = []

            async def capture_send(chain, *_a, **_kw):
                sent_chains.append(list(getattr(chain, "chain", ())))
                return {"message_id": "bot-sent-99"}

            ev.send = capture_send
            prepared = {
                "channel": channel,
                "event_id": "user-anchor-42",
                "event_ref": f"ref-{umo}",
                "voice_reply_policy": policy,
                "context": NS(scope=NS(kind=NS(value=channel))),
                "native_input": NS(text="写个小故事"),
            }
            prepare_core_reply_event(ev, prepared, authorize=_allow)
            core = ev.get_extra(CORE_REPLY_CONTEXT_EXTRA)

            async def renderer(_ctx, chunk, **_kw):
                for _ in range(intervening_count):
                    record_group_chat_activity(umo)
                return _fake_audio(chunk)

            with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
                task = core["_dispatch_post_text_delivery"](
                    voice_spec={"visible_text": "一段故事。", "spans": ((0, "一段故事。"),), "renderer": renderer},
                )
                await asyncio.wait_for(task, 2.0)
            return sent_chains, core

        # 1. Private chat: ZERO extra bridge text even if activity changes.
        priv_chains, _ = await run_case(channel="private", intervening_count=3, umo="onebot:FriendMessage:priv-1")
        self.assertEqual(len(priv_chains), 1)
        self.assertTrue(all(isinstance(c, Record) for c in priv_chains[0]))

        # 2. Group chat with 0 or 1 intervening messages: ZERO extra bridge text.
        grp_zero, _ = await run_case(channel="group", intervening_count=0, umo="onebot:GroupMessage:grp-0")
        self.assertEqual(len(grp_zero), 1)
        self.assertTrue(any(isinstance(c, Record) for c in grp_zero[0]))
        self.assertFalse(any(isinstance(c, Plain) for c in grp_zero[0]))

        grp_one, _ = await run_case(channel="group", intervening_count=1, umo="onebot:GroupMessage:grp-1")
        self.assertEqual(len(grp_one), 1)
        self.assertFalse(any(isinstance(c, Plain) for c in grp_one[0]))

        # 3. Group chat with >=2 intervening messages: sends 1 [Reply(id=anchor), Plain(bridge)] right before Record!
        grp_drift, core_drift = await run_case(channel="group", intervening_count=2, umo="onebot:GroupMessage:grp-2")
        self.assertEqual(len(grp_drift), 2)
        self.assertIsInstance(grp_drift[0][0], Reply)
        self.assertEqual(grp_drift[0][0].id, "user-anchor-42")
        self.assertIsInstance(grp_drift[0][1], Plain)
        self.assertTrue(grp_drift[0][1].text.strip())
        self.assertTrue(any(isinstance(c, Record) for c in grp_drift[1]))
        self.assertTrue(core_drift["_voice_reply_diagnostics"][-1]["drift_bridge_sent"])
        self.assertGreaterEqual(group_chat_activity_seq("onebot:GroupMessage:grp-2"), 2)

    async def test_explicit_asmr_presence_pulse_and_in_character_failure_feedback(self):
        from unittest.mock import patch

        policy = VoiceReplyPolicy(trigger_mode="always", generation_mode="model_tag", segment_mode="whole")
        voice_bundle = parse_turn_intent_bundle(
            {"media_request": "voice", "turn_posture": "playful", "turn_tone": "warm", "memory_recall_need": "none"},
        )

        # 1. Explicit long ASMR triggers private typing/recording presence pulse during synthesis.
        typing_mock = AsyncMock(return_value={"state": "accepted"})
        ev_ok = FakeEvent()
        ev_ok.get_platform_name = lambda: "aiocqhttp"
        ev_ok.unified_msg_origin = "onebot:FriendMessage:asmr-pulse"
        sent_ok: list[list] = []

        async def send_ok(chain, *_a, **_kw):
            sent_ok.append(list(getattr(chain, "chain", ())))
            return {"message_id": "m-ok"}

        ev_ok.send = send_ok
        prep_ok = {
            "channel": "private",
            "event_id": "ev-asmr-1",
            "event_ref": "ref-asmr-1",
            "voice_reply_policy": policy,
            "laya_turn_bundle": voice_bundle,
            "context": NS(scope=NS(kind=NS(value="private"))),
            "native_input": NS(text="发个长长的asmr嘛"),
        }
        prepare_core_reply_event(
            ev_ok,
            prep_ok,
            authorize=_allow,
            application=NS(presence=NS(typing=typing_mock)),
        )
        core_ok = ev_ok.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def delayed_render(_ctx, chunk, **_kw):
            await asyncio.sleep(0.05)
            return _fake_audio(chunk)

        long_asmr = _make_long_asmr_text()
        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task = core_ok["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": long_asmr, "spans": ((0, long_asmr),), "renderer": delayed_render},
            )
            await asyncio.wait_for(task, 5.0)
        self.assertGreaterEqual(typing_mock.await_count, 1)
        self.assertGreaterEqual(len(sent_ok), 3)

        # 2. Full TTS error on EXPLICIT voice/ASMR sends natural in-character feedback (never silent black hole!).
        ev_fail = FakeEvent()
        ev_fail.get_platform_name = lambda: "aiocqhttp"
        ev_fail.unified_msg_origin = "onebot:FriendMessage:asmr-fail"
        sent_fail: list[list] = []

        async def send_fail(chain, *_a, **_kw):
            sent_fail.append(list(getattr(chain, "chain", ())))
            return {"message_id": "m-fail"}

        ev_fail.send = send_fail
        prep_fail = {
            "channel": "private",
            "event_id": "ev-asmr-fail",
            "event_ref": "ref-asmr-fail",
            "voice_reply_policy": policy,
            "laya_turn_bundle": voice_bundle,
            "context": NS(scope=NS(kind=NS(value="private"))),
            "native_input": NS(text="给我录一段哄睡语音"),
        }
        prepare_core_reply_event(ev_fail, prep_fail, authorize=_allow)
        core_fail = ev_fail.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        async def failing_renderer(_ctx, _chunk, **_kw):
            raise TimeoutError("tts_timeout")

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task_fail = core_fail["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": "晚安呀。", "spans": ((0, "晚安呀。"),), "renderer": failing_renderer},
            )
            await asyncio.wait_for(task_fail, 2.0)

        self.assertEqual(len(sent_fail), 1)
        self.assertIsInstance(sent_fail[0][0], Plain)
        self.assertIn("语音", sent_fail[0][0].text)
        self.assertTrue(core_fail["_voice_reply_diagnostics"][-1]["failure_feedback_sent"])

        # 3. Ambient TTS error stays quiet (text reply was already delivered).
        none_bundle = parse_turn_intent_bundle(
            {"media_request": "none", "turn_posture": "casual", "turn_tone": "neutral", "memory_recall_need": "none"},
        )
        ev_amb = FakeEvent()
        ev_amb.get_platform_name = lambda: "aiocqhttp"
        ev_amb.unified_msg_origin = "onebot:FriendMessage:ambient-fail"
        sent_amb: list[list] = []

        async def send_amb(chain, *_a, **_kw):
            sent_amb.append(list(getattr(chain, "chain", ())))
            return {"message_id": "m-amb"}

        ev_amb.send = send_amb
        prep_amb = {
            "channel": "private",
            "event_id": "ev-amb-fail",
            "event_ref": "ref-amb-fail",
            "voice_reply_policy": policy,
            "laya_turn_bundle": none_bundle,
            "context": NS(scope=NS(kind=NS(value="private"))),
            "native_input": NS(text="随便聊聊"),
        }
        prepare_core_reply_event(ev_amb, prep_amb, authorize=_allow)
        core_amb = ev_amb.get_extra(CORE_REPLY_CONTEXT_EXTRA)

        with patch("astrbot_host.core_reply.QQ_RECORD_PART_PACE_SECONDS", 0.0):
            task_amb = core_amb["_dispatch_post_text_delivery"](
                voice_spec={"visible_text": "随便聊聊。", "spans": ((0, "随便聊聊。"),), "renderer": failing_renderer},
            )
            await asyncio.wait_for(task_amb, 2.0)

        self.assertEqual(sent_amb, [])
