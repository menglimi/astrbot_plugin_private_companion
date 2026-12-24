"""Regression tests for dialogue-over-schedule continuity, cadence scene transition,
judge conflict detection, and post_meal temporal ordering.
"""

from __future__ import annotations

from pathlib import Path
import unittest

from companion_v2.agenda import planning_output
from companion_v2.foundation.isolation import scan_source_tree
from companion_v2.proactive import cadence, persona_judge, prompts
from companion_v2.proactive.configuration import GROUP
from companion_v2.system_prompts import background_rules, catalog, configuration as sp_config


class DialogueOverScheduleContinuityTests(unittest.TestCase):
    def test_state_maintenance_guidance_budget_anchors_and_dialogue_precedence(self):
        guidance = background_rules.STATE_MAINTENANCE_GUIDANCE
        self.assertLessEqual(len(guidance), 1100)
        for anchor in (
            "state_age_minutes",
            "recent_turn_clock",
            "active_life_lease",
            "settled_routine_receipts",
            "review_after_minutes",
            "[用户发言]",
            "recent_assistant_replies",
            "now_schedule.current",
        ):
            self.assertIn(anchor, guidance)
        self.assertNotIn("关心、建议、邀请", guidance)
        self.assertIn("近期私聊自述", guidance)
        self.assertIn("未执行的 now_schedule.current", guidance)

    def test_contact_timing_and_judge_guidance_precedence_and_budgets(self):
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), 1800)
        self.assertLessEqual(len(background_rules.PROACTIVE_JUDGE_GUIDANCE), 1500)
        self.assertLessEqual(len(background_rules.CONTACT_GUIDANCE), sp_config.MAX_PROMPT_CHARS)
        self.assertLessEqual(len(background_rules.PROACTIVE_JUDGE_GUIDANCE), sp_config.MAX_PROMPT_CHARS)
        sp_config.validate_values(dict(catalog.FIELD_DEFAULTS))

        full_daily_guidance = "\n".join((
            background_rules.CONTACT_GUIDANCE,
            background_rules.CONTACT_EVIDENCE,
            background_rules.CONTACT_FORMAT,
            prompts.PURPOSE_INSTRUCTIONS["greeting"],
            prompts.DEDUP_INSTRUCTION,
            prompts.REACTION_INSTRUCTION,
            prompts.POKE_INSTRUCTION,
            prompts.TIMING_ANCHOR_INSTRUCTION,
        ))
        self.assertLess(len(full_daily_guidance), 2100)

        # Scene continuity precedence aligned across compose, timing anchor, and judge.
        self.assertIn("近期私聊自述", background_rules.CONTACT_GUIDANCE)
        self.assertIn("预生成 daily_schedule", background_rules.CONTACT_GUIDANCE)
        self.assertIn("私聊比 role_state 更新时以最新对话为准", prompts.TIMING_ANCHOR_INSTRUCTION)
        self.assertIn("daily_schedule", prompts.TIMING_ANCHOR_INSTRUCTION)
        self.assertIn("自然过渡", prompts.TIMING_ANCHOR_INSTRUCTION)
        self.assertIn("近期私聊", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("另一场景", background_rules.PROACTIVE_JUDGE_GUIDANCE)
        self.assertIn("未执行日程", background_rules.PROACTIVE_JUDGE_GUIDANCE)

        # Preserve pinned guard phrases across compose and judge.
        for phrase in (
            "不用急着回",
            "报备进度",
            "is_workday=true",
            "常规班次",
            "外部记忆",
            "跨零点",
            "period 只说明一天中的时段",
            "应理解为快下班，而不是去上班",
            "角色自己先前发出的主动消息只是当时那样表达",
            "人格中的「关心健康/监督饮食」本身不是证据",
        ):
            self.assertIn(phrase, prompts.INSTRUCTION)
        for phrase in (
            "不用急着回",
            "看到再回",
            "rewrite",
            "疑问句同样携带事实预设",
            "必须有材料直接支持，否则 drop",
            "contact_now 是 UTC 机器时间",
            "period 只说明一天中的时段",
            "你又/总是/老是",
            "刚/刚才/刚刚",
            "绝不把鲜活个性改写成平庸礼貌客服体",
            "proactive_draft.recent_timing",
            'category="facts"',
        ):
            self.assertIn(phrase, persona_judge.INSTRUCTION)
        for banned in ("橘猫", "太阳雨", "吐司"):
            self.assertNotIn(banned, background_rules.CONTACT_GUIDANCE)
            self.assertNotIn(banned, background_rules.PROACTIVE_JUDGE_GUIDANCE)

    def test_cadence_short_gap_transition_guidance_preserves_forbid_gang_opener(self):
        # Short dialogue gap (< 45m) emits scene-transition allowance while keeping forbid_gang_opener intact.
        recent_with_gang = (
            {"owner": GROUP, "delivered_at": "2026-12-06T09:00:00+00:00", "text": "窗外风吹得树叶响。"},
            {"owner": GROUP, "delivered_at": "2026-12-06T10:00:00+00:00", "text": "刚才路过书店买了支笔。"},
        )
        short_tel = cadence.analyze_recent_cadence(
            recent_with_gang,
            purpose="life",
            minutes_since_latest_dialogue=12,
        )
        self.assertTrue(short_tel.forbid_gang_opener)
        self.assertTrue(any("禁止以「刚」「刚才」「刚刚」起头" in d for d in short_tel.directives))
        self.assertIn(cadence.SHORT_DIALOGUE_SCENE_TRANSITION_DIRECTIVE, short_tel.directives)

        # drop_fragment posture guidance explicitly notes short-gap scene transition without gang opener.
        payload = short_tel.to_payload(posture="drop_fragment")
        self.assertEqual(payload["posture"], "drop_fragment")
        self.assertIn(cadence.POSTURE_GUIDANCE["drop_fragment"], payload["directives"])
        self.assertIn("自然过渡", cadence.POSTURE_GUIDANCE["drop_fragment"])
        self.assertIn("刚/刚才/刚刚", cadence.POSTURE_GUIDANCE["drop_fragment"])

        # Long gap (>= 45m) and official alerts do NOT inject short-gap transition directive.
        long_tel = cadence.analyze_recent_cadence(
            recent_with_gang,
            purpose="life",
            minutes_since_latest_dialogue=60,
        )
        self.assertNotIn(cadence.SHORT_DIALOGUE_SCENE_TRANSITION_DIRECTIVE, long_tel.directives)
        alert_tel = cadence.analyze_recent_cadence(
            recent_with_gang,
            purpose="environment",
            official_alert=True,
            minutes_since_latest_dialogue=10,
        )
        self.assertNotIn(cadence.SHORT_DIALOGUE_SCENE_TRANSITION_DIRECTIVE, alert_tel.directives)

        # Empty history with no timing signals stays neutral.
        neutral = cadence.analyze_recent_cadence(())
        self.assertEqual(neutral.directives, ())

    def test_post_meal_temporal_ordering_instruction(self):
        self.assertIn("post_meal", planning_output.ACTIVITY_KIND_HINT)
        self.assertIn("实际餐次（meal）结束之后", planning_output.ACTIVITY_KIND_HINT)
        self.assertIn("不可倒排在正餐之前", planning_output.ACTIVITY_KIND_HINT)
        self.assertIn(planning_output.ACTIVITY_KIND_HINT, planning_output.INSTRUCTION)

    def test_touched_companion_v2_modules_pass_isolation_guard(self):
        root = Path(__file__).resolve().parents[1] / "companion_v2"
        report = scan_source_tree(root, package_name="companion_v2")
        touched = {
            "agenda/planning_output.py",
            "proactive/cadence.py",
            "proactive/prompts.py",
            "proactive/service.py",
            "system_prompts/background_rules.py",
        }
        hits = [v for v in report.violations if v.relative_path.replace("\\", "/") in touched]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
