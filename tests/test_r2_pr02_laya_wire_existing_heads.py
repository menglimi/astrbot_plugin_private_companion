"""Regression and adversarial tests for R2 PR-02 (wiring existing Laya TurnIntentBundle heads)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

from astrbot_host.native_extensions.reality.reality_touch_camera import RealityTouchCameraMixin
from astrbot_host.native_extensions.reality.wakeup_alarm import WakeupAlarmMixin
from astrbot_host.native_extensions.reality_camera import explicit_camera_request
from companion_v2.conversation.group_interjection import openings
from companion_v2.conversation.group_joke_boundary import (
    PLAYFUL_EASE_DELTA,
    STRONG_OBJECTION_DELTA,
    classify_joke_signal,
)
from companion_v2.conversation.group_observation import (
    fold_mood,
    history_items,
    joke_guard,
    moment_portrait,
)
from companion_v2.conversation.multimodal_gate import (
    evaluate_sticker_turn_gate,
    evaluate_voice_turn_gate,
    is_explicit_sticker_request,
    is_explicit_voice_request,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.foundation.refs import ScopeKind
from companion_v2.proactive.screen_events import ScreenContactEvents
from companion_v2.qzone.inbox import LIKE_ONLY, READY, SKIP_LOW_INFO, triage_comment
from companion_v2.relationships.group_network import fold_event


UTC = timezone.utc


def _laya_bundle(**kwargs) -> TurnIntentBundle:
    evaluated = tuple(kwargs.keys())
    host_opts = ()
    if "host_tool_hint" in kwargs:
        hint = kwargs["host_tool_hint"]
        host_opts = tuple(
            dict.fromkeys(("none", "camera_peek", "alarm_control", *(() if hint is None else (hint,))))
        )
    return TurnIntentBundle(
        source="laya_bundle",
        evaluated_heads=evaluated,
        host_tool_options=host_opts,
        **kwargs,
    )


class PR02WireExistingLayaHeadsTests(unittest.IsolatedAsyncioTestCase):
    def test_multimodal_voice_and_sticker_consume_turn_intent_bundle(self):
        # Idiom / negation with Laya media_request="none" must NOT trigger voice or sticker.
        bundle_none = _laya_bundle(media_request="none", sticker_pref_signal="none", turn_posture="casual")
        self.assertFalse(is_explicit_voice_request("别唱双簧了，发语音也不行", turn_intent_bundle=bundle_none))
        self.assertFalse(is_explicit_sticker_request("我朋友说发个表情包吧", turn_intent_bundle=bundle_none))

        # Laya explicit voice / singing / sticker / voice_lang are authoritative.
        bundle_voice = _laya_bundle(media_request="voice", turn_posture="casual")
        self.assertTrue(is_explicit_voice_request("念一段给我听", turn_intent_bundle=bundle_voice))
        self.assertTrue(
            evaluate_voice_turn_gate(user_text="念一段", turn_intent_bundle=bundle_voice).allow
        )

        bundle_ja = _laya_bundle(media_request="none", voice_lang="ja", turn_posture="casual")
        self.assertTrue(is_explicit_voice_request("用大阪腔念一句", turn_intent_bundle=bundle_ja))

        bundle_sticker = _laya_bundle(media_request="sticker", turn_posture="playful")
        self.assertTrue(is_explicit_sticker_request("斗图", turn_intent_bundle=bundle_sticker))
        self.assertTrue(
            evaluate_sticker_turn_gate(user_text="斗图", turn_intent_bundle=bundle_sticker).allow
        )

        bundle_text_only = _laya_bundle(media_request="text_only", turn_posture="casual")
        self.assertFalse(is_explicit_voice_request("发语音给我听呀", turn_intent_bundle=bundle_text_only))
        self.assertFalse(is_explicit_sticker_request("来发表情包", turn_intent_bundle=bundle_text_only))

    def test_group_joke_boundary_resolves_playful_irony_contradiction(self):
        # Golden adversarial #1: "笑死我真的生气了" with Laya playful_tease MUST ease, NEVER lock!
        playful_bundle = _laya_bundle(group_mood="playful_tease", turn_posture="playful")
        sig, delta = classify_joke_signal("笑死我真的生气了", turn_intent_bundle=playful_bundle)
        self.assertEqual(sig, "playful_ease")
        self.assertEqual(delta, PLAYFUL_EASE_DELTA)

        # Genuine anger from Laya heated + hostile still raises strong_objection.
        angry_bundle = _laya_bundle(group_mood="heated", turn_posture="hostile")
        sig_angry, delta_angry = classify_joke_signal("别拿我开玩笑了", turn_intent_bundle=angry_bundle)
        self.assertEqual(sig_angry, "strong_objection")
        self.assertEqual(delta_angry, STRONG_OBJECTION_DELTA)

    def test_group_observation_interjection_and_network_consume_laya_without_false_confession(self):
        now = datetime(2026, 6, 15, 12, 0, tzinfo=UTC)
        calm = _laya_bundle(group_mood="calm", turn_posture="casual", turn_tone="warm")
        playful = _laya_bundle(group_mood="playful_tease", turn_posture="playful")
        heated = _laya_bundle(group_mood="heated", turn_posture="hostile")
        help_req = _laya_bundle(group_mood="help_request", turn_posture="casual")

        # "我好喜欢这首歌" under calm must NOT trigger confession!
        song_items = history_items(
            ({"type": "group_member_message", "speaker_id": "u1", "received_at": now.isoformat(), "text": "我好喜欢这首歌"},)
        )
        folded_song = fold_mood(None, song_items, now, turn_intent_bundle=calm)
        self.assertEqual(folded_song["mood_scores"]["confession"], 0.0)
        self.assertEqual(folded_song["mood_scores"]["tension"], 0.0)

        # "急了" under playful_tease must raise tease, NOT tension!
        meme_items = history_items(
            ({"type": "group_member_message", "speaker_id": "u2", "received_at": now.isoformat(), "text": "急了急了哈哈"},)
        )
        folded_meme = fold_mood(None, meme_items, now, turn_intent_bundle=playful)
        self.assertGreater(folded_meme["mood_scores"]["tease"], 0.0)
        self.assertEqual(folded_meme["mood_scores"]["tension"], 0.0)
        self.assertEqual(joke_guard(meme_items, now, turn_intent_bundle=playful)["level"], "normal")
        self.assertEqual(moment_portrait(meme_items, "u2", turn_intent_bundle=playful)["cue"], "playful")

        # Interjection openings driven by Laya heads.
        self.assertIn("refusal", openings("随便聊聊", turn_intent_bundle=heated))
        self.assertIn("open_question", openings("这题怎么做", turn_intent_bundle=help_req))
        self.assertIn("joke_reaction", openings("哈哈", turn_intent_bundle=playful))

        # Group network tone driven by Laya bundle.
        ctx = SimpleNamespace(
            scope=SimpleNamespace(
                kind=ScopeKind.GROUP,
                installation_id="inst",
                platform="qq",
                bot_id="bot",
                account_id="acc",
                native_scope_id="grp-1",
            ),
            role_binding=SimpleNamespace(role=SimpleNamespace(subject_id="role-1")),
        )
        e1 = SimpleNamespace(
            principal=SimpleNamespace(native_account_id="u1"),
            received_at=now,
            scoped_key="k1",
            event_id="k1",
        )
        e2 = SimpleNamespace(
            principal=SimpleNamespace(native_account_id="u2"),
            received_at=now + timedelta(seconds=15),
            scoped_key="k2",
            event_id="k2",
        )
        doc = fold_event(None, context=ctx, event=e1, text="好喜欢这首歌", turn_intent_bundle=playful)
        doc = fold_event(doc, context=ctx, event=e2, text="我也是", turn_intent_bundle=playful)
        self.assertEqual(next(iter(doc["edges"].values()))["tone"], "banter")

    def test_camera_request_delegates_to_laya_host_tool_hint(self):
        peek_bundle = _laya_bundle(host_tool_hint="camera_peek")
        none_bundle = _laya_bundle(host_tool_hint="none")
        self.assertTrue(explicit_camera_request("帮我瞅一眼桌子", turn_intent_bundle=peek_bundle))
        self.assertFalse(explicit_camera_request("我的摄像头坏了别拍", turn_intent_bundle=none_bundle))
        self.assertTrue(
            RealityTouchCameraMixin._reality_touch_camera_request_matches(
                "帮我瞅一眼", turn_intent_bundle=peek_bundle
            )
        )
        self.assertFalse(
            RealityTouchCameraMixin._reality_touch_camera_request_matches(
                "摄像头坏了", turn_intent_bundle=none_bundle
            )
        )

    async def test_wakeup_feedback_fixes_negation_trap_and_respects_laya_gate(self):
        class _DummyAlarm(WakeupAlarmMixin):
            def __init__(self, llm_call=None):
                self._llm_call = llm_call

        # Laya says non-alarm chat -> 0 extra LLM calls!
        llm_spy = AsyncMock(return_value="snooze")
        alarm_with_llm = _DummyAlarm(llm_call=llm_spy)
        none_bundle = _laya_bundle(host_tool_hint="none")
        self.assertEqual(
            await alarm_with_llm._classify_wakeup_feedback(
                "今天早上天气真好", 10, user_id="u1", turn_intent_bundle=none_bundle
            ),
            ("other", 0),
        )
        llm_spy.assert_not_awaited()

        # Golden adversarial: "不想再睡会了，已经起了" MUST be awake, NEVER snooze!
        offline_alarm = _DummyAlarm(llm_call=None)
        intent, mins = await offline_alarm._classify_wakeup_feedback(
            "不想再睡会了，已经起了", 10, user_id="u1"
        )
        self.assertEqual((intent, mins), ("awake", 0))

    def test_qzone_triage_uses_structural_rules_and_laya_choice_without_word_list(self):
        self.assertEqual(triage_comment("   ").action, "skip")
        self.assertEqual(triage_comment("👍👍").action, "like_only")
        self.assertEqual(triage_comment("666").action, "like_only")
        self.assertEqual(triage_comment("好看吗？").ambiguous, False)
        self.assertEqual(triage_comment("真羡慕啊").ambiguous, True)
        self.assertEqual(triage_comment("好耶", gate_choice="like_only").reason, LIKE_ONLY)
        self.assertEqual(triage_comment("好耶", gate_choice="reply").reason, READY)
        self.assertEqual(triage_comment("好耶", gate_choice="skip").reason, SKIP_LOW_INFO)

    def test_screen_events_goodnight_detection_uses_laya_or_private_closing(self):
        self.assertTrue(
            ScreenContactEvents._is_goodnight_delivery(
                {"text": "好啦早点歇着"},
                turn_intent_bundle=_laya_bundle(private_closing_intent="closing"),
            )
        )
        self.assertFalse(
            ScreenContactEvents._is_goodnight_delivery(
                {"text": "晚安玛卡巴卡明天几点"},
                turn_intent_bundle=_laya_bundle(private_closing_intent="continue"),
            )
        )
        self.assertTrue(ScreenContactEvents._is_goodnight_delivery({"text": "晚安，睡个好觉呀"}))


if __name__ == "__main__":
    unittest.main()
