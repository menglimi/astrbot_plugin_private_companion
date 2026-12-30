"""Unit tests for breath anchors, prompt slimming, arc_continuation context, and soft Laya prescreen."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import unittest

from companion_v2.proactive.configuration import GROUP
from companion_v2.proactive.persona_judge import prescreen_proactive_draft
from companion_v2.proactive.prompts import (
    ARC_CONTINUATION_PURPOSE,
    DEDUP_INSTRUCTION,
    RHYTHM_INSTRUCTION,
    history_materials,
)
from companion_v2.proactive.reactive_continuation import (
    MAX_PROACTIVE_MOMENT_CHARS,
    POSTURE_BREATH_ANCHORS,
    ReactiveContinuationBuilder,
)
from companion_v2.system_prompts import background_rules


class _StubMultiHeadLaya:
    def __init__(self, answers: dict):
        self._answers = answers

    async def classify_questions(self, _state, _questions, **_kwargs):
        return {"status": "ok", "mode": "remote", "answers": self._answers}


class BreathAnchorsAndArcContinuationTests(unittest.IsolatedAsyncioTestCase):
    def test_moment_tail_uses_posture_breath_anchors_without_400_char_inflation(self):
        for posture, expected_range in (
            ("gentle_call", "3-12字"),
            ("drop_fragment", "5-22字"),
            ("share_thought", "10-35字"),
            ("afterglow_rejoin", "10-35字"),
        ):
            tail = ReactiveContinuationBuilder.build_proactive_moment_tail(
                local_weekday="周二",
                local_time="20:28",
                minutes_since_latest_dialogue=16.0,
                angle="轻唤对方看看还在不在",
                posture=posture,
                body_chars_limit=400,  # live preset default must NOT leak as "400 字以内"
                arc_hint="中段还是有点别扭",
            )
            self.assertLessEqual(len(tail), MAX_PROACTIVE_MOMENT_CHARS)
            self.assertIn(expected_range, tail, posture)
            self.assertNotIn("400 字以内", tail)
            self.assertIn("中段还是有点别扭", tail)

        self.assertIn("3-12字", POSTURE_BREATH_ANCHORS["gentle_call"])
        self.assertIn("5-22字", POSTURE_BREATH_ANCHORS["drop_fragment"])
        self.assertIn("10-35字", POSTURE_BREATH_ANCHORS["share_thought"])

    def test_recent_self_proactive_upgrades_to_arc_continuation_while_older_stays_dedup_candidate(self):
        now = datetime(2026, 12, 29, 14, 0, tzinfo=timezone.utc)
        history = (
            {
                "owner": GROUP,
                "delivered_at": (now - timedelta(minutes=180)).isoformat(),
                "text": "上午的旧主动消息",
            },
            {
                "owner": GROUP,
                "delivered_at": (now - timedelta(minutes=19)).isoformat(),
                "text": "耳机里倒回去听了两遍，中段还是有点别扭",
            },
        )
        materials = history_materials(
            history,
            dedup_active=True,
            sent_cutoff=now - timedelta(minutes=240),
            now=now,
            timezone_name="Asia/Shanghai",
        )
        self.assertEqual([m.purpose for m in materials], ["dedup_candidate", ARC_CONTINUATION_PURPOSE])
        fresh_payload = json.loads(materials[1].payload)
        self.assertEqual(fresh_payload["arc_role"], "recent_self_thought")
        self.assertIn("arc_continuation", DEDUP_INSTRUCTION)

    def test_prompt_slimming_removes_conservative_skip_bias_while_keeping_epistemic_bounds(self):
        self.assertNotIn("未回应时优先留白", background_rules.CONTACT_GUIDANCE)
        self.assertNotIn("联系偏密时寒暄skip", RHYTHM_INSTRUCTION)
        self.assertNotIn("导致此刻突兀，优先 decision=\"skip\"", background_rules.CONTACT_PLAN_GUIDANCE)
        self.assertIn("arc_continuation", background_rules.CONTACT_PLAN_GUIDANCE)
        for token in ("不在身边", "查行踪", "叫停", "defer_minutes"):
            self.assertIn(token, background_rules.CONTACT_PLAN_GUIDANCE)

    async def test_laya_prescreen_never_unilaterally_drops_and_attaches_soft_signal_only(self):
        entry = {
            "purpose": "chat",
            "body": "真希望被炉能直接搬进音乐厅",
            "local": {"local_time": "13:55", "period": "下午"},
        }
        # Extreme duplicate / bad timing / drop confidence MUST NEVER short-circuit drop (resolved=False).
        for answers in (
            {
                "proactive_judge_triage": {"choice": "drop", "answer_confidence": 0.99},
                "proactive_draft_quality": {"score": 1.0, "answer_confidence": 0.99},
            },
            {
                "proactive_judge_triage": {"choice": "send", "answer_confidence": 0.85},
                "proactive_is_duplicate": {"probability": 0.99, "value": True},
            },
            {
                "proactive_judge_triage": {"choice": "send", "answer_confidence": 0.85},
                "proactive_timing_ok": {"probability": 0.01, "value": False},
            },
        ):
            verdict = await prescreen_proactive_draft(
                entry, laya_service=_StubMultiHeadLaya(answers), threshold=65,
            )
            self.assertFalse(verdict.resolved)
            self.assertEqual(verdict.triage, "drop")

        # High-confidence clean send still fast-passes (resolved=True).
        fast_send = await prescreen_proactive_draft(
            entry,
            laya_service=_StubMultiHeadLaya({
                "proactive_judge_triage": {"choice": "send", "answer_confidence": 0.92},
                "proactive_draft_quality": {"score": 4.3, "answer_confidence": 0.85},
                "proactive_is_duplicate": {"probability": 0.05, "value": False},
                "proactive_timing_ok": {"probability": 0.92, "value": True},
            }),
            threshold=65,
        )
        self.assertTrue(fast_send.resolved)
        self.assertEqual(fast_send.triage, "send")


if __name__ == "__main__":
    unittest.main()
