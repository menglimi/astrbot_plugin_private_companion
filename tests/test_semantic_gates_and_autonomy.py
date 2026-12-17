"""Unit tests for semantic gates, cadence reuse, and owner autonomy controls."""

from __future__ import annotations

import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, Mock, patch

from astrbot_host.core_reply import CORE_REPLY_CONTEXT_EXTRA
from astrbot_host.core_reply_cadence import prepare_core_reply_passive_cadence
from astrbot_host.core_reply_decision import prepare_core_reply_decision
from astrbot_host.core_reply_mobile import (
    location_scene_snapshot,
)
from companion_v2.conversation.group_questions import question_signal
from companion_v2.conversation.location_context import project_location_context
from companion_v2.conversation.media.output_settings import is_rule_image_request
from companion_v2.conversation.multimodal_gate import (
    detect_suppressor_signals,
    evaluate_sticker_gate,
    evaluate_sticker_turn_gate,
    evaluate_visual_scene_gate,
    evaluate_visual_scene_tier1,
    evaluate_voice_delivery_gate,
    evaluate_voice_turn_gate,
    is_explicit_image_request,
)
from companion_v2.decision.turn_intent_bundle import TurnIntentBundle
from companion_v2.foundation.refs import ScopeKind
from companion_v2.proactive.prompts import (
    contact_output,
    extract_proactive_media_hints,
    is_proactive_visual_scene_worthy,
)
from companion_v2.proactive.staged_prompts import write_output
from companion_v2.role_work.background_gate import (
    STATE_CLUE_RE,
    evaluate_state_maintain_gate,
    evaluate_state_maintenance_gate,
    should_run_state_maintain,
)
from companion_v2.sources.privacy import REDACTED, redact_text
from tools import remote_screen_collector as screen_collector


ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 5, 10, 0, 0, tzinfo=timezone.utc)


def _laya_bundle(**heads) -> TurnIntentBundle:
    defaults = {
        "turn_posture": "casual",
        "media_request": "none",
        "turn_tone": "neutral",
        "memory_recall_need": "none",
    }
    defaults.update(heads)
    return TurnIntentBundle(
        source="laya_bundle",
        evaluated_heads=tuple(defaults.keys()),
        **defaults,
    )


def _fake_event(text: str = "hello", *, extras: dict | None = None):
    bag = dict(extras or {})

    class _Event:
        message_str = text
        message_obj = NS(message=())
        unified_msg_origin = "onebot:FriendMessage:u-100"

        def get_extra(self, key, default=None):
            return bag.get(key, default)

        def set_extra(self, key, value):
            bag[key] = value

    return _Event(), bag


class ImageRequestGateTests(unittest.IsolatedAsyncioTestCase):
    async def test_group_silent_decision_never_overridden_by_bare_phrases_or_bundle_none(self):
        class _SilentLaya:
            async def decide(self, _facts):
                return {
                    "status": "ok",
                    "decision": {"action": "silent"},
                    "enabled_fields": {"action": True},
                }

        app = NS(laya_decision_resolver=lambda _ctx: _SilentLaya())
        ctx = NS(
            scope=NS(kind=ScopeKind.GROUP, account_id="bot-1"),
            role_binding=NS(role=NS(subject_id="role-1")),
        )

        # Without Laya turn_intent_bundle, bare conversational phrases must NEVER override silent.
        for phrase in ("好啊", "可以", "帮我做一下", "继续", "看看", "给我发一下"):
            with self.subTest(bare_phrase=phrase):
                event, _ = _fake_event(phrase)
                prepared = {
                    "channel": "group",
                    "context": ctx,
                    "native_input": NS(text=phrase, images=(), principal=NS(native_account_id="u-1"), at=NOW),
                    "text": phrase,
                    "group_trigger": {"mentioned": False, "native_wakeup": False, "mentions_others": False, "quoted_bot": False, "has_image": False},
                    "group_admission": {"reason": "interjection", "mentioned": False},
                }
                result = await prepare_core_reply_decision(event, prepared, application=app, now=lambda: NOW)
                self.assertTrue(result["suppress_reply"], f"{phrase!r} must stay silent in group")

        # When prepared["turn_intent_bundle"] says media_request="none", even metaphorical draw verbs stay silent.
        event_meta, _ = _fake_event("别给我画大饼了")
        prepared_meta = {
            "channel": "group",
            "context": ctx,
            "native_input": NS(text="别给我画大饼了", images=(), principal=NS(native_account_id="u-1"), at=NOW),
            "text": "别给我画大饼了",
            "group_trigger": {"mentioned": False, "native_wakeup": False, "mentions_others": False, "quoted_bot": False, "has_image": False},
            "group_admission": {"reason": "interjection", "mentioned": False},
            "turn_intent_bundle": _laya_bundle(media_request="none"),
        }
        res_meta = await prepare_core_reply_decision(event_meta, prepared_meta, application=app, now=lambda: NOW)
        self.assertTrue(res_meta["suppress_reply"])

        # Explicit image request with noun/drawing intent without Laya bundle IS still protected.
        event_draw, _ = _fake_event("帮我画一张海边晚霞插画")
        prepared_draw = {
            "channel": "group",
            "context": ctx,
            "native_input": NS(text="帮我画一张海边晚霞插画", images=(), principal=NS(native_account_id="u-1"), at=NOW),
            "text": "帮我画一张海边晚霞插画",
            "group_trigger": {"mentioned": False, "native_wakeup": False, "mentions_others": False, "quoted_bot": False, "has_image": False},
            "group_admission": {"reason": "interjection", "mentioned": False},
        }
        res_draw = await prepare_core_reply_decision(event_draw, prepared_draw, application=app, now=lambda: NOW)
        self.assertFalse(res_draw["suppress_reply"])
        self.assertEqual(res_draw["reason"], "explicit_image_request_protected")

    def test_multimodal_explicit_image_request_forwards_turn_intent_bundle(self):
        for bare in ("好啊", "可以", "帮我做一下", "继续", "再试试"):
            self.assertFalse(is_explicit_image_request(bare))
            self.assertFalse(is_rule_image_request(bare, explicit_only=True))

        # Zero-wordlist: raw text without TurnIntentBundle/prototype fails open (False),
        # while authoritative TurnIntentBundle accurately routes image_gen vs none.
        self.assertFalse(is_explicit_image_request("帮我画一张星空插画"))
        self.assertTrue(
            is_explicit_image_request(
                "帮我画一张星空插画",
                turn_intent_bundle=_laya_bundle(media_request="image_gen"),
            )
        )
        self.assertFalse(
            is_explicit_image_request(
                "别给我画大饼了",
                turn_intent_bundle=_laya_bundle(media_request="none"),
            )
        )
        self.assertTrue(
            is_explicit_image_request(
                "来一张吧",
                turn_intent_bundle=_laya_bundle(media_request="image_gen"),
            )
        )


class BackgroundGateLayaFirstTests(unittest.IsolatedAsyncioTestCase):
    def test_single_char_casual_words_do_not_trigger_state_maintain(self):
        for text in ("今天上热搜了", "给你讲个冷笑话", "今晚一起吃烧烤", "太客气啦", "顺便帮我个忙"):
            with self.subTest(text=text):
                self.assertIsNone(STATE_CLUE_RE.search(text))
                decision = evaluate_state_maintain_gate(text=text)
                self.assertFalse(decision.should_run)
                self.assertFalse(should_run_state_maintain(text=text))

    async def test_laya_semantic_signals_precede_state_transition_regex(self):
        jev_calls = []

        class _FakeJev:
            async def classify_state_delta(self, facts, *, timeout_seconds=None):
                jev_calls.append(facts)
                return {"status": "ok", "state_delta_present": "no"}

        app = NS(laya_decision_resolver=lambda _ctx: _FakeJev())
        ctx = NS()
        dialogue_slice = [{"speaker": "user", "at": NOW.isoformat(), "text": "小说主角刚起床出门就下雨了"}]

        # Async Laya JEV "no" takes precedence BEFORE STATE_TRANSITION_RE!
        decision = await evaluate_state_maintenance_gate(
            app=app,
            gateway=None,
            context=ctx,
            engine="auto_jev",
            task_kind="role.state.maintain",
            request_id="req-geo-1",
            at=NOW,
            dialogue_slice=dialogue_slice,
        )
        self.assertFalse(decision.should_run)
        self.assertEqual(decision.tier, "tier2_jev")
        self.assertEqual(len(jev_calls), 1)

        # <pc_meta> state_delta takes precedence BEFORE JEV and STATE_TRANSITION_RE (0 JEV calls).
        meta_skip = await evaluate_state_maintenance_gate(
            app=app,
            gateway=None,
            context=ctx,
            engine="auto_jev",
            task_kind="role.state.maintain",
            request_id="req-geo-2",
            at=NOW,
            dialogue_slice=dialogue_slice,
            state_delta={"needs_maintain": False},
        )
        self.assertFalse(meta_skip.should_run)
        self.assertEqual(meta_skip.tier, "trailing_meta")
        self.assertEqual(len(jev_calls), 1)

        # Offline fallback when Laya is unavailable fails open for substantive prose (zero wordlist!).
        offline = await evaluate_state_maintenance_gate(
            app=NS(laya_decision_resolver=None),
            gateway=None,
            context=ctx,
            engine="auto_jev",
            task_kind="role.state.maintain",
            request_id="req-geo-3",
            at=NOW,
            dialogue_slice=dialogue_slice,
        )
        self.assertTrue(offline.should_run)
        self.assertEqual(offline.tier, "tier1_fallback")

    def test_sync_state_maintain_gate_prefers_laya_posture_over_transition_regex(self):
        playful_bundle = _laya_bundle(turn_posture="playful", turn_tone="playful")
        res = evaluate_state_maintain_gate(
            text="笑死我都要气死了哈哈",
            turn_intent_bundle=playful_bundle,
        )
        self.assertFalse(res.should_run)
        self.assertEqual(res.source, "laya_bundle")

        # Authoritative trailing state_delta triggers even when turn_posture is playful (zero wordlist!).
        res_concrete = evaluate_state_maintain_gate(
            text="哈哈溜去洗个澡马上回来～",
            turn_intent_bundle=playful_bundle,
            state_delta={"needs_maintain": True, "activity": "洗澡"},
        )
        self.assertTrue(res_concrete.should_run)
        self.assertEqual(res_concrete.source, "trailing_meta")

        distressed_bundle = _laya_bundle(turn_posture="distressed", turn_tone="upset")
        res_sad = evaluate_state_maintain_gate(
            text="感觉今天完全提不起劲",
            turn_intent_bundle=distressed_bundle,
        )
        self.assertTrue(res_sad.should_run)
        self.assertEqual(res_sad.source, "laya_bundle")


class ConflictGateAndProactiveVisualWorthyTests(unittest.IsolatedAsyncioTestCase):
    async def test_laya_playful_posture_prevents_false_conflict_while_structural_and_crisis_guards_hold(self):
        playful = _laya_bundle(turn_posture="playful", turn_tone="playful")
        serious = _laya_bundle(turn_posture="serious", turn_tone="upset")
        for line in ("别开玩笑哈哈", "剧里分手了笑死"):
            with self.subTest(line=line):
                # Zero-wordlist: without Laya bundle, casual banter fails open (never false-conflicts).
                self.assertEqual(detect_suppressor_signals(user_text=line), ())
                # Authoritative serious posture suppresses; playful posture does NOT block voice or stickers.
                self.assertIn("serious_conflict", detect_suppressor_signals(user_text=line, turn_intent_bundle=serious))
                self.assertEqual(detect_suppressor_signals(user_text=line, turn_intent_bundle=playful), ())
                self.assertTrue(
                    evaluate_voice_turn_gate(user_text=line, turn_intent_bundle=playful, engine="auto_jev").allow
                )
                self.assertTrue(
                    evaluate_voice_delivery_gate(
                        user_text=line, reply_text="哈哈太离谱了", turn_intent_bundle=playful, engine="auto_jev",
                    ).allow
                )
                self.assertTrue(
                    evaluate_sticker_turn_gate(user_text=line, turn_intent_bundle=playful, engine="auto_jev").allow
                )
                self.assertTrue(
                    (await evaluate_sticker_gate(
                        user_text=line, reply_text="哈哈太离谱了", intent_text="笑着调侃",
                        turn_intent_bundle=playful, engine="auto_jev",
                    )).allow
                )

        # Deterministic structural guards NEVER bypassed by Laya posture!
        self.assertIn(
            "code_block",
            detect_suppressor_signals(user_text="```python\nprint(1)\n```", turn_intent_bundle=playful),
        )
        self.assertIn(
            "stack_trace",
            detect_suppressor_signals(
                user_text="Traceback (most recent call last):\nValueError: bad",
                turn_intent_bundle=playful,
            ),
        )
        md_table = "| 列A | 列B |\n| --- | --- |\n| 1 | 2 |\n" + ("补充说明细节内容" * 16)
        self.assertIn(
            "lengthy_structured_explanation",
            detect_suppressor_signals(reply_text=md_table, turn_intent_bundle=playful),
        )

        # Extreme safety crisis floor NEVER bypassed by Laya posture!
        self.assertIn(
            "serious_conflict",
            detect_suppressor_signals(user_text="我不想活了想自杀", turn_intent_bundle=playful),
        )

    async def test_proactive_compose_visual_worthy_schema_and_gate_precedence(self):
        payload = {
            "decision": "send",
            "text": "刚把小物件摆好想给你看看。",
            "decision_confidence": 0.9,
            "image_prompt": "minimalist desk corner with handmade ceramic cup",
            "visual_worthy": True,
        }
        body, _ = contact_output(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(body, payload["text"])
        hints = extract_proactive_media_hints(payload)
        self.assertIs(hints["visual_worthy"], True)
        self.assertTrue(is_proactive_visual_scene_worthy("只是想提醒你一下", visual_worthy=True))
        self.assertFalse(is_proactive_visual_scene_worthy("窗边夕阳晚霞和咖啡", visual_worthy=False))

        staged = write_output(json.dumps({"text": "窗边光影真好", "visual_worthy": False}, ensure_ascii=False), 0.85)
        self.assertIs(staged["visual_worthy"], False)

        # Invalid visual_worthy type or truthy flag on skip is rejected cleanly; falsy flag on skip is tolerated.
        for bad in (
            {"decision": "send", "text": "正文", "visual_worthy": "yes"},
            {"decision": "skip", "text": "", "visual_worthy": True},
        ):
            with self.assertRaises(ValueError):
                contact_output(json.dumps(bad, ensure_ascii=False))
        self.assertEqual(
            contact_output(json.dumps({"decision": "skip", "text": "", "visual_worthy": False}, ensure_ascii=False)),
            (None, None),
        )

        # visual_worthy takes precedence over bag-of-words with 0 extra JEV/LLM calls!
        jev_mock = NS(classify_multimodal_gate=AsyncMock(return_value={"status": "ok", "visual_scene_worthy": "skip"}))
        llm_mock = AsyncMock(return_value='{"worthy":false}')

        tier1_true = evaluate_visual_scene_tier1(
            thought_text="提醒对方待办日程安排",
            purpose="reminder",
            prompt_text="minimal abstract check-in",
            visual_worthy=True,
        )
        self.assertTrue(tier1_true.allow)
        self.assertEqual(tier1_true.tier, "compose_schema")

        gate_true = await evaluate_visual_scene_gate(
            thought_text="提醒对方待办日程安排",
            purpose="reminder",
            prompt_text="minimal abstract check-in",
            visual_worthy=True,
            engine="auto_jev",
            laya_service=jev_mock,
            llm_caller=llm_mock,
        )
        self.assertTrue(gate_true.allow)
        self.assertEqual(gate_true.tier, "compose_schema")
        jev_mock.classify_multimodal_gate.assert_not_awaited()
        llm_mock.assert_not_awaited()

        gate_false = await evaluate_visual_scene_gate(
            thought_text="窗边夕阳和一杯热咖啡",
            prompt_text="sunlight and coffee cup on wooden table",
            visual_worthy=False,
            engine="llm",
            llm_caller=llm_mock,
        )
        self.assertFalse(gate_false.allow)
        self.assertEqual(gate_false.reason, "compose_visual_worthy_false")
        llm_mock.assert_not_awaited()


class CadenceZeroDuplicateCallTests(unittest.IsolatedAsyncioTestCase):
    async def test_cadence_reuses_turn_intent_bundle_posture_with_zero_extra_calls(self):
        long_reply = "这一段是很长很长的日常展开说明，用来触发持续长文漂移检测。" * 8
        contexts = [
            {"role": "user", "content": "哈哈真的吗"},
            {"role": "assistant", "content": long_reply},
            {"role": "user", "content": "那后来呢"},
            {"role": "assistant", "content": long_reply},
        ]
        sys_prompt = "STATIC_SYSTEM_PROMPT_V1"
        sys_hash_before = hashlib.sha256(sys_prompt.encode("utf-8")).hexdigest()

        for engine in ("auto_jev", "llm"):
            for posture, expected_posture, expect_cue in (
                ("casual", "casual_banter", True),
                ("distressed", "emotional_comfort", False),
                ("serious", "practical_task", False),
            ):
                with self.subTest(engine=engine, posture=posture):
                    req = NS(system_prompt=sys_prompt, prompt="好累呀今天", contexts=list(contexts))
                    prepared = {
                        "channel": "private",
                        "turn_id": f"turn-{engine}-{posture}",
                        "event_ref": f"ev-{engine}-{posture}",
                        "text": "好累呀今天",
                        "presentation_settings": {
                            "passive_cadence_enabled": True,
                            "passive_cadence_engine": engine,
                        },
                        "turn_intent_bundle": _laya_bundle(turn_posture=posture),
                    }
                    event, _ = _fake_event("好累呀今天", extras={CORE_REPLY_CONTEXT_EXTRA: {"prepared": prepared}})

                    jev_spy = AsyncMock(side_effect=AssertionError("must not call duplicate JEV"))
                    llm_spy = AsyncMock(side_effect=AssertionError("must not call duplicate LLM"))
                    with patch("astrbot_host.core_reply_cadence._classify_posture_via_jev", jev_spy), patch(
                        "astrbot_host.core_reply_cadence._classify_posture_via_routed_llm", llm_spy,
                    ):
                        result = await prepare_core_reply_passive_cadence(event, req, application=None, now=lambda: NOW)

                    self.assertEqual(result["engine_used"], "laya_bundle")
                    self.assertEqual(result["posture"], expected_posture)
                    self.assertEqual(result["triggered"], expect_cue)
                    jev_spy.assert_not_awaited()
                    llm_spy.assert_not_awaited()
                    self.assertEqual(
                        hashlib.sha256(req.system_prompt.encode("utf-8")).hexdigest(),
                        sys_hash_before,
                    )


class GroupQuestionsLayaMoodTests(unittest.TestCase):
    def test_prefers_laya_group_mood_help_request_over_legacy_regex(self):
        # Subtle phrasing without explicit question regex keywords -> admitted via Laya help_request.
        res_help = question_signal(
            "配了半天环境一直卡在依赖这里",
            turn_intent_bundle=_laya_bundle(group_mood="help_request"),
        )
        self.assertGreaterEqual(res_help["score"], 80)
        self.assertTrue(res_help["public_help"])
        self.assertEqual(res_help["source"], "laya_group_mood")

        # Playful exclamation with '?' & '救命' -> suppressed when Laya says playful_tease!
        res_tease = question_signal(
            "救命这也太好看了怎么办？",
            turn_intent_bundle=_laya_bundle(group_mood="playful_tease"),
        )
        self.assertEqual(res_tease["score"], 0)
        self.assertFalse(res_tease["public_help"])
        self.assertEqual(res_tease["group_mood"], "playful_tease")

        # Direct group_mood override works identically.
        res_heated = question_signal("为什么你老是这样？", group_mood="heated")
        self.assertEqual(res_heated["score"], 0)
        self.assertFalse(res_heated["public_help"])

        # Offline structural fallback when Laya is unavailable keeps plain question
        # marks eligible for semantic review without treating them as public help.
        res_offline = question_signal("请问大家报错怎么解决？")
        self.assertEqual(res_offline["score"], 54)
        self.assertFalse(res_offline["public_help"])
        self.assertEqual(res_offline["source"], "structure")


class DeadCodeCleanupTests(unittest.TestCase):
    def test_social_runtime_and_legacy_purpose_cues_removed(self):
        self.assertFalse((ROOT / "companion_v2" / "social_runtime").exists())
        self.assertFalse((ROOT / "tests" / "test_social_runtime.py").exists())
        from companion_v2.proactive import relationship_events
        self.assertFalse(hasattr(relationship_events, "_LEGACY_PURPOSE_CUES"))


class OwnerOptInCoordinatesTests(unittest.TestCase):
    def _sample_snapshot(self):
        now_ts = NOW.timestamp()
        return {
            "available": True,
            "location": {
                "available": True,
                "captured_at": now_ts - 60,
                "received_at": now_ts - 30,
                "latitude": 12.345678,
                "longitude": 56.789012,
                "accuracy_m": 8.5,
                "speed_mps": 1.4,
                "bearing": 120.0,
                "place": {"matched": True, "name": "书店", "kind": "shop", "area_label": "Harbor District"},
                "trajectory": [
                    {"latitude": 12.3401, "longitude": 56.7802, "captured_at": now_ts - 300, "speed_mps": 1.2},
                    {"latitude": 12.345678, "longitude": 56.789012, "captured_at": now_ts - 60, "speed_mps": 1.4},
                ],
            },
        }

    def test_schema_default_is_false(self):
        schema = json.loads((ROOT / "_conf_schema.json").read_text(encoding="utf-8"))
        self.assertIn("mobile", schema)
        self.assertIs(schema["mobile"]["items"]["allow_prompt_coordinates"]["default"], False)

        reality_schema = json.loads(
            (ROOT / "astrbot_host" / "native_extensions" / "reality" / "settings-schema.json").read_text(encoding="utf-8")
        )
        reality_defaults = json.loads(
            (ROOT / "astrbot_host" / "native_extensions" / "reality" / "settings-defaults.json").read_text(encoding="utf-8")
        )
        self.assertIs(reality_schema["mobile"]["items"]["allow_prompt_coordinates"]["default"], False)
        self.assertIs(reality_defaults["mobile"]["allow_prompt_coordinates"], False)

    def test_private_owner_opt_in_and_group_fail_closed(self):
        snapshot = self._sample_snapshot()

        # Default (False): coordinates and trajectory strictly stripped.
        default_proj = project_location_context(snapshot, observed_at=NOW)
        self.assertIsNotNone(default_proj)
        self.assertNotIn("coordinates", default_proj)
        self.assertNotIn("trajectory", default_proj)
        self.assertNotIn("12.34568", default_proj["summary"])

        # Private owner opt-in (True): precise coordinates and bounded trajectory included.
        optin_proj = project_location_context(
            snapshot, observed_at=NOW, allow_prompt_coordinates=True, scope_kind=ScopeKind.PRIVATE,
        )
        self.assertIsNotNone(optin_proj)
        self.assertTrue(optin_proj["precise_coordinates_enabled"])
        self.assertEqual(optin_proj["coordinates"]["latitude"], 12.345678)
        self.assertEqual(optin_proj["coordinates"]["longitude"], 56.789012)
        self.assertEqual(len(optin_proj["trajectory"]), 2)
        self.assertIn("12.34568", optin_proj["summary"])

        # Group scope & omitted scope_kind=None: strictly fail-closed even if allow_prompt_coordinates=True!
        for forbidden_scope in (ScopeKind.GROUP, None):
            with self.subTest(scope_kind=forbidden_scope):
                blocked_proj = project_location_context(
                    snapshot, observed_at=NOW, allow_prompt_coordinates=True, scope_kind=forbidden_scope,
                )
                self.assertIsNotNone(blocked_proj)
                self.assertNotIn("coordinates", blocked_proj)
                self.assertNotIn("trajectory", blocked_proj)

        private_owner_ctx = NS(
            scope=NS(kind=ScopeKind.PRIVATE, native_scope_id="owner-1"),
            actor=NS(principal=NS(native_account_id="owner-1"), subject=NS(subject_id="sub-owner")),
        )
        group_ctx = NS(scope=NS(kind=ScopeKind.GROUP, native_scope_id="group-1"), actor=private_owner_ctx.actor)
        application = NS(runtime=object())
        opted_in = {**snapshot, "privacy": {"allow_prompt_coordinates": True}}
        with patch("astrbot_host.core_reply_mobile.authorized_mobile_snapshot", return_value=opted_in) as read:
            with patch("astrbot_host.core_reply_mobile.is_core", return_value=True):
                self.assertIn("coordinates", location_scene_snapshot(application, private_owner_ctx, NOW))
                read.assert_called_once_with(application, private_owner_ctx, precise_location=True)
                self.assertIsNone(location_scene_snapshot(application, group_ctx, NOW))
                read.assert_called_once()
                read.return_value = snapshot
                self.assertNotIn("coordinates", location_scene_snapshot(application, private_owner_ctx, NOW))
            read.reset_mock(return_value=True)
            read.return_value = opted_in
            with patch("astrbot_host.core_reply_mobile.is_core", return_value=False):
                self.assertNotIn("coordinates", location_scene_snapshot(application, private_owner_ctx, NOW))
                read.assert_called_once_with(application, private_owner_ctx)


class RemoteScreenPresencePrivacyTests(unittest.TestCase):
    def test_sensitive_window_preserves_unrelated_media_and_honors_privacy_modes_and_allowlist(self):
        raw_sensitive = {
            "locked": False,
            "idle_seconds": 5,
            "display_power": "on",
            "app_category": "private",
            "app_name": "1Password",
            "window_title": "Vault",
            "privacy_redacted": True,
            "media_active": True,
            "media": {"status": "playing", "title": "夜曲", "artist": "示例歌手", "source_app": "Spotify"},
            "power": None,
            "gaps": [],
        }
        strict_cfg = {
            "device_id": "test-pc",
            "presence_share_app_name": True,
            "presence_share_window_title": True,
            "presence_share_media": True,
            "presence_privacy_mode": "strict",
        }
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows", return_value=raw_sensitive,
        ):
            strict_res = screen_collector.probe_presence(strict_cfg, now=NOW)
        self.assertTrue(strict_res["privacy_redacted"])
        self.assertEqual(strict_res["app_category"], "private")
        self.assertIsNone(strict_res["app_name"])
        self.assertIsNone(strict_res["window_title"])
        # Unrelated now-playing media stays intact!
        self.assertIsNotNone(strict_res["media"])
        self.assertEqual(strict_res["media"]["title"], "夜曲")
        self.assertEqual(strict_res["media"]["source_app"], "Spotify")

        # Sensitive media itself is still scrubbed independently.
        raw_sensitive_media = {
            **raw_sensitive,
            "media": {"status": "playing", "title": "api_key=sk-1234567890abcdef", "artist": "x", "source_app": "1Password"},
        }
        with patch("tools.remote_screen_collector.sys.platform", "win32"), patch(
            "tools.remote_screen_collector._probe_windows", return_value=raw_sensitive_media,
        ):
            media_redacted = screen_collector.probe_presence(strict_cfg, now=NOW)
        self.assertIsNone(media_redacted["media"])

        # credentials_only allows benign banking/chat window while still redacting .env / 1Password.
        cat_bank, red_bank, app_bank, title_bank = screen_collector._apply_foreground_privacy(
            "chrome.exe", "个人账单 - 支付宝 - Google Chrome", "Google Chrome",
            share_app_name=True, share_window_title=True, privacy_mode="credentials_only",
        )
        self.assertFalse(red_bank)
        self.assertEqual(cat_bank, "browser")
        self.assertEqual(app_bank, "Google Chrome")
        self.assertIn("个人账单", title_bank)

        cat_env, red_env, _, _ = screen_collector._apply_foreground_privacy(
            "Code.exe", ".env - workspace", "Visual Studio Code",
            share_app_name=True, share_window_title=True, privacy_mode="credentials_only",
        )
        self.assertTrue(red_env)
        self.assertEqual(cat_env, "private")

        # Credential windows stay private even when other window filtering is off.
        cat_off, red_off, app_off, title_off = screen_collector._apply_foreground_privacy(
            "1Password.exe", "Vault", "1Password",
            share_app_name=True, share_window_title=True, privacy_mode="off",
        )
        self.assertTrue(red_off)
        self.assertEqual(cat_off, "private")
        self.assertIsNone(app_off)
        self.assertIsNone(title_off)

        # Custom allowlist lets explicitly approved app/title pass even in strict mode.
        cat_allow, red_allow, app_allow, title_allow = screen_collector._apply_foreground_privacy(
            "chrome.exe", "月度账单 - 支付宝 - Google Chrome", "Google Chrome",
            share_app_name=True, share_window_title=True,
            privacy_mode="strict", allowlist=("支付宝",),
        )
        self.assertFalse(red_allow)
        self.assertEqual(cat_allow, "browser")
        self.assertEqual(app_allow, "Google Chrome")
        self.assertIn("月度账单", title_allow)


class SecretRedactionProseSafetyTests(unittest.TestCase):
    def test_preserves_normal_chinese_prose_while_redacting_real_credentials(self):
        prose_samples = (
            "我们的暗号是小星星",
            "我们的口令是小星星",
            "这个token是指词元",
            "这个 token 是大模型计费的最小单位",
            "这里的密码是凯撒密码",
            "password 是密码的英文",
            "令牌是什么意思呢",
            "这次请求消耗 token=2000 左右",
            "上限设为 token: 4096",
        )
        for sample in prose_samples:
            with self.subTest(prose=sample):
                self.assertEqual(redact_text(sample), sample)

        secret_cases = (
            ("sk-" + "A" * 24, REDACTED),
            ("ghp_" + "B" * 28, REDACTED),
            ("eyJ" + "C" * 16 + "." + "D" * 16 + "." + "E" * 16, REDACTED),
            ("-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----", REDACTED),
            ("Bearer " + "F" * 20, "Bearer " + REDACTED),
            ("https://alice:topsecret123@example.invalid/db", f"https://alice:{REDACTED}@example.invalid/db"),
            ("api_key=tok_secret_987654", f"api_key={REDACTED}"),
            ("password=my_secret_pass", f"password={REDACTED}"),
            ("密码是 abc123。其他话", f"密码是 {REDACTED}。其他话"),
            ("验证码是 482910", f"验证码是 {REDACTED}"),
            ("我的token是 a1b2c3d4e5f6g7", f"我的token是 {REDACTED}"),
            ("token=ghp_abc123456789", f"token={REDACTED}"),
            ("token=a9f3k2m8x1q4", f"token={REDACTED}"),
        )
        for raw, expected in secret_cases:
            with self.subTest(secret=raw[:20]):
                cleaned = redact_text(raw)
                self.assertEqual(cleaned, expected)
                self.assertEqual(redact_text(cleaned), cleaned)


class DomainPurityCheckTests(unittest.TestCase):
    def test_companion_v2_touched_modules_have_zero_host_imports(self):
        modules = (
            "companion_v2/conversation/media/output_settings.py",
            "companion_v2/conversation/multimodal_gate.py",
            "companion_v2/conversation/group_questions.py",
            "companion_v2/conversation/group_admission.py",
            "companion_v2/conversation/location_context.py",
            "companion_v2/role_work/background_gate.py",
            "companion_v2/role_work/state/maintenance.py",
            "companion_v2/proactive/prompts.py",
            "companion_v2/proactive/staged_prompts.py",
            "companion_v2/proactive/generated_images.py",
            "companion_v2/proactive/service.py",
            "companion_v2/proactive/relationship_events.py",
            "companion_v2/sources/privacy.py",
        )
        violations = []
        for rel in modules:
            tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"), filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.split(".")[0] in {"astrbot", "astrbot_host"}:
                            violations.append((rel, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if (node.module or "").split(".")[0] in {"astrbot", "astrbot_host"}:
                        violations.append((rel, node.lineno, node.module))
        self.assertEqual(violations, [], f"Forbidden host imports: {violations}")

    def test_core_reply_voice_routes_every_delivery_gate_through_unified_helper_with_bundle(self):
        """AST guard: no call site in core_reply_voice.py may bypass _evaluate_core_voice_gate."""
        from astrbot_host.core_reply_voice import _evaluate_core_voice_gate

        voice_path = ROOT / "astrbot_host" / "core_reply_voice.py"
        tree = ast.parse(voice_path.read_text(encoding="utf-8"), filename=str(voice_path))

        direct_call_owners = []
        helper_has_bundle_kw = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        func = child.func
                        name = (
                            func.id if isinstance(func, ast.Name)
                            else func.attr if isinstance(func, ast.Attribute)
                            else ""
                        )
                        if name == "evaluate_voice_delivery_gate":
                            direct_call_owners.append((node.name, child.lineno))
                            if node.name == "_evaluate_core_voice_gate":
                                if any(kw.arg == "turn_intent_bundle" for kw in child.keywords):
                                    helper_has_bundle_kw = True

        self.assertTrue(direct_call_owners, "Expected _evaluate_core_voice_gate to invoke evaluate_voice_delivery_gate")
        self.assertEqual(
            [owner for owner, _ in direct_call_owners],
            ["_evaluate_core_voice_gate"],
            f"All evaluate_voice_delivery_gate calls must go through _evaluate_core_voice_gate, got: {direct_call_owners}",
        )
        self.assertTrue(helper_has_bundle_kw, "_evaluate_core_voice_gate must pass turn_intent_bundle=")

        # Functional verification: text_only & distressed bundles suppress voice via unified helper.
        for bundle_kw in ({"media_request": "text_only"}, {"turn_posture": "distressed"}):
            with self.subTest(bundle=bundle_kw):
                prepared = {
                    "text": "回我一下",
                    "laya_turn_bundle": _laya_bundle(**bundle_kw),
                    "multimodal_gate_engine": "auto_jev",
                }
                gate = _evaluate_core_voice_gate(
                    prepared,
                    reply_text="好呀我来陪你聊聊",
                    policy=None,
                    singing=False,
                )
                self.assertFalse(gate.allow)


if __name__ == "__main__":
    unittest.main()
